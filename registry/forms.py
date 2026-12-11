from django import forms
from django.db.models import Q
from django.utils import timezone

from accounts.models import Role, User

from .models import (
    Address,
    Entity,
    EntityRole,
    Holding,
    Officer,
    Person,
    ShareClass,
    ShareTransaction,
)


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


def _client_managers(also=None):
    """Active users who hold the Client manager role (plus the one already on the record)."""
    holds_role = Q(
        is_active=True,
        role_assignments__role=Role.CLIENT_MANAGER,
        role_assignments__ended_at__isnull=True,
    )
    if also:
        holds_role |= Q(pk=also)
    return User.objects.filter(holds_role).distinct()


class EntityForm(forms.ModelForm):
    month_change_reason = forms.CharField(
        required=False,
        label="Reason the annual return month changed",
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Needed only when you change the annual return month.",
    )

    class Meta:
        model = Entity
        fields = [
            "name",
            "entity_type",
            "company_number",
            "nzbn",
            "status",
            "incorporation_date",
            "annual_return_month",
            "office",
            "client_manager",
            "fyi_client_link",
            "notes",
        ]
        widgets = {"incorporation_date": DateInput(), "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current = self.instance.client_manager_id if self.instance.pk else None
        self.fields["client_manager"].queryset = _client_managers(also=current)
        self.fields["client_manager"].empty_label = "Not assigned"
        self.fields[
            "annual_return_month"
        ].help_text = "December and January are allowed but will be flagged for checking."
        self.original_month = self.instance.annual_return_month if self.instance.pk else None
        if not self.instance.pk:
            del self.fields["month_change_reason"]

    def month_changed(self):
        return self.cleaned_data.get("annual_return_month") != self.original_month

    def clean(self):
        cleaned = super().clean()
        if (
            self.instance.pk
            and "annual_return_month" in cleaned
            and self.month_changed()
            and not cleaned.get("month_change_reason", "").strip()
        ):
            self.add_error("month_change_reason", "Say why the annual return month changed.")
        return cleaned


class ChildForm(forms.ModelForm):
    """A form for a record that belongs to one company."""

    def __init__(self, *args, entity, **kwargs):
        super().__init__(*args, **kwargs)
        self.entity = entity
        self.instance.entity = entity


class EntityRoleForm(ChildForm):
    class Meta:
        model = EntityRole
        fields = ["role", "start_date", "ignition_service_link"]
        widgets = {"start_date": DateInput()}

    def clean_role(self):
        role = self.cleaned_data["role"]
        clash = self.entity.roles.filter(role=role, end_date__isnull=True).exclude(
            pk=self.instance.pk
        )
        if clash.exists():
            raise forms.ValidationError(
                "This company already has that role. End the existing one first."
            )
        return role


class OfficerForm(ChildForm):
    class Meta:
        model = Officer
        fields = ["person", "officer_type", "appointed_on", "consent_document_link"]
        widgets = {"appointed_on": DateInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["person"].queryset = Person.objects.filter(archived_on__isnull=True)


class AddressForm(ChildForm):
    class Meta:
        model = Address
        fields = ["address_type", "address", "is_ake_address", "effective_from"]
        widgets = {"effective_from": DateInput(), "address": forms.Textarea(attrs={"rows": 3})}

    def clean_address_type(self):
        address_type = self.cleaned_data["address_type"]
        clash = self.entity.addresses.filter(
            address_type=address_type, effective_to__isnull=True
        ).exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError(
                "There is already a current address of this type. End that one first."
            )
        return address_type


class ShareClassForm(ChildForm):
    class Meta:
        model = ShareClass
        fields = ["name", "rights"]
        widgets = {"rights": forms.Textarea(attrs={"rows": 3})}


class HoldingForm(ChildForm):
    OPENING_TYPES = [
        (
            ShareTransaction.Type.OPENING_BALANCE,
            "Opening balance (we don't hold the earlier history)",
        ),
        (ShareTransaction.Type.ISSUE, "Issue of shares"),
    ]

    holders = forms.ModelMultipleChoiceField(
        queryset=Person.objects.none(),
        help_text="Choose more than one for a joint holding (Ctrl-click).",
    )
    opening_type = forms.ChoiceField(choices=OPENING_TYPES, label="First ledger entry")
    opening_quantity = forms.IntegerField(min_value=1, label="Number of shares")

    class Meta:
        model = Holding
        fields = [
            "share_class",
            "holders",
            "start_date",
            "opening_type",
            "opening_quantity",
            "notes",
        ]
        widgets = {"start_date": DateInput(), "notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["share_class"].queryset = self.entity.share_classes.filter(
            end_date__isnull=True
        )
        self.fields["holders"].queryset = Person.objects.filter(archived_on__isnull=True)


class ShareTransactionForm(ChildForm):
    class Meta:
        model = ShareTransaction
        fields = [
            "holding",
            "transaction_type",
            "quantity",
            "transaction_date",
            "other_holding",
            "document_link",
            "notes",
        ]
        widgets = {"transaction_date": DateInput(), "notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        holdings = self.entity.holdings.filter(end_date__isnull=True)
        self.fields["holding"].queryset = holdings
        self.fields["other_holding"].queryset = holdings
        self.fields["other_holding"].label = "Transfer to (for a transfer only)"
        self.fields[
            "other_holding"
        ].help_text = "The matching 'transfer in' entry is added for you."
        Type = ShareTransaction.Type
        labels = dict(Type.choices)
        labels[Type.TRANSFER_OUT] = "Transfer to another holding"
        self.fields["transaction_type"].choices = [
            (value, labels[value]) for value in Type.values if value != Type.TRANSFER_IN
        ]

    def clean(self):
        cleaned = super().clean()
        holding = cleaned.get("holding")
        kind = cleaned.get("transaction_type")
        quantity = cleaned.get("quantity")
        other = cleaned.get("other_holding")
        if not (holding and kind and quantity):
            return cleaned
        if kind == ShareTransaction.Type.TRANSFER_OUT:
            if not other:
                self.add_error("other_holding", "Choose the holding the shares go to.")
            elif other == holding:
                self.add_error("other_holding", "Choose a different holding.")
            elif other.share_class_id != holding.share_class_id:
                self.add_error("other_holding", "Both holdings must be in the same share class.")
        elif other:
            self.add_error("other_holding", "Leave this empty unless the entry is a transfer.")
        if kind in ShareTransaction.DECREASES and quantity > holding.quantity():
            self.add_error("quantity", f"This holding has only {holding.quantity()} shares.")
        return cleaned


class PersonForm(forms.ModelForm):
    class Meta:
        model = Person
        fields = [
            "kind",
            "full_name",
            "company_number",
            "email",
            "date_of_birth",
            "residential_address",
            "identity_details",
        ]
        widgets = {
            "date_of_birth": DateInput(),
            "residential_address": forms.Textarea(attrs={"rows": 3}),
            "identity_details": forms.Textarea(attrs={"rows": 3}),
        }


class EndForm(forms.Form):
    """Ending or archiving always asks for a date and a reason."""

    date = forms.DateField(widget=DateInput(), initial=timezone.localdate)
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))


CHILD_FORMS = {
    "role": EntityRoleForm,
    "officer": OfficerForm,
    "address": AddressForm,
    "share-class": ShareClassForm,
}
