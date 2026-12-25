from django.db import models
from django.db import transaction

from base import libs


class Bill(models.Model):
    serial                  = models.CharField(max_length = 50, null = True, blank = True, unique = True)
    cash                    = models.DecimalField(max_digits = 20, decimal_places = 2, default = 0) 
    instapay                = models.DecimalField(max_digits = 20, decimal_places = 2, default = 0) 
    visa                    = models.DecimalField(max_digits = 20, decimal_places = 2, default = 0)
    hour_price              = models.DecimalField(max_digits = 15, decimal_places = 2, default = 0) 
    half_hour_price         = models.DecimalField(max_digits = 15, decimal_places = 2, default = 0) 
    time_price              = models.DecimalField(max_digits = 20, decimal_places = 2, default = 0) 
    total_price             = models.DecimalField(max_digits = 20, decimal_places = 2, default = 0) 
    products_price          = models.DecimalField(max_digits = 20, decimal_places = 2, default = 0) 
    is_subscription         = models.BooleanField(default = False) 
    subscription            = models.ForeignKey('base.SubscriptionInstance', on_delete = models.PROTECT, related_name = 'subscription_bills_set', null = True, blank = True)
    is_active               = models.BooleanField(default = True)
    is_calculations_updated = models.BooleanField(default = False) #define whether the bill calculations has been updated by a user
    is_allowed_age          = models.BooleanField(default = True)  #define whether one of the children in the bill must have his parents or not
    children_count          = models.IntegerField(default = 0)
    children                = models.ManyToManyField('base.Child', related_name = "child_bills_set")
    branch                  = models.ForeignKey('base.Branch', on_delete = models.PROTECT, related_name = 'branch_bills_set')
    discount_value          = models.DecimalField(max_digits = 10, decimal_places = 4, default = 0, blank = True)
    discount_type           = models.CharField(max_length = 50, null = True, blank = True)
    discount                = models.ForeignKey('base.Discount', on_delete = models.PROTECT, related_name = 'discount_bills_set', null = True, blank = True)
    calculations_updated_by = models.ForeignKey('base.User', on_delete = models.PROTECT, null = True, blank = True, related_name = 'calculations_updated_bills_set')
    notes_updated_by        = models.ForeignKey('base.User', on_delete = models.PROTECT, null = True, blank = True, related_name = 'notes_updated_bills_set')
    created_by              = models.ForeignKey('base.User', on_delete = models.PROTECT, related_name = 'created_bills_set')
    finished_by             = models.ForeignKey('base.User', on_delete = models.PROTECT, null = True, blank = True, related_name = 'finished_bills_set')
    spent_time              = models.IntegerField(default = 0)
    finished                = models.DateTimeField(null = True)
    created                 = models.DateTimeField(auto_now_add = True)
    updated                 = models.DateTimeField(auto_now = True)
    notes                   = models.TextField(null = True, blank = True, default = None)
    #reservations
    #shift

    def save(self, force_insert=False, force_update=False, using=None, update_fields=None):
        is_new = self.pk is None
        with transaction.atomic(using=using):
            super().save(force_insert, force_update, using, update_fields)

            if is_new and not self.serial:
                if self.id >= 100_000_000:
                    raise ValueError('Eight-digit bill serial capacity has been reached.')

                # This multiplier keeps the 8-digit ID mapping unique.
                scrambled_id = (self.id * 17_389 + 541) % 100_000_000
                serial_digits = f'{scrambled_id:08d}'
                self.serial = f'{serial_digits[:4]}-{serial_digits[4:]}'

                super().save(update_fields=['serial'], using=using)

    @property
    def money_unbalance(self):
        return libs.calculate_money_unbalance(self.total_price, self.cash, self.visa, self.instapay)

    @property
    def has_notes(self):
        return bool(self.notes)
    


    def update_products_price(self):
        total               = self.product_bills_set.aggregate(total=models.Sum("total_price")).get("total", 0) or 0
        self.products_price = total
        self.save(update_fields=["products_price", 'updated'])

    def update_total_price(self):
        self.total_price = self.products_price + self.time_price
        self.save(update_fields=["total_price", 'updated'])
    

    def __str__(self):
        child = self.children.first()
        return f"#{self.id} {child.name}" if child else f"#{self.id}"
