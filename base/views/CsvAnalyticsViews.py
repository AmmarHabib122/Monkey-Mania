from rest_framework import generics
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError, PermissionDenied
from django.utils.translation import gettext as _
from rest_framework.filters import SearchFilter
from rest_framework.response import Response
from django.db.models.functions import Coalesce
from datetime import date, datetime, time, timedelta
import re
from collections import defaultdict
from django.db.models import Sum, IntegerField, DecimalField, Count
from django.db.models import OuterRef, Subquery, Q

from base import serializers
from base import models
from base import permissions
from base import libs


class RoleAccessList:
    role_access_list    = ['owner', 'admin', 'manager', 'reception']


class CsvAnalyticsFile(RoleAccessList, APIView):
    role_access_list    = ['owner', 'admin', 'manager', 'reception']
    permission_classes  = [permissions.Authenticated, permissions.RoleAccess]
    pagination_class    = None
    
    def get(self, request):
        branches  = libs.get_branch_ids(self)
        type      = request.query_params.get("type")
        start_date, end_date, is_date_range = libs.get_date_range(self)
        
        
        if type == 'phone_number':
            phone_regex = re.compile(r"\D")

            bills_query = models.Bill.objects.all()
            if is_date_range   and   start_date == end_date:
                bills_query = libs.get_all_instances_in_a_day_query(bills_query, start_date)
            elif is_date_range:
                bills_query = libs.get_all_instances_in_a_date_range_query(bills_query, start_date, end_date)
            
            
            if branches != ['all']:
                bills_query = bills_query.filter(branch_id__in=branches)

            children_phone_numbers = (
                models.ChildPhoneNumber.objects
                .filter(child__child_bills_set__in=bills_query)
                .select_related('child', 'phone_number')
                .only(
                    'child__name',
                    'phone_number__id',
                    'phone_number__value',
                    'phone_number__created',
                )
                .distinct()
            )

            phone_data = {}

            for cpn in children_phone_numbers.iterator(chunk_size=1000):
                phone = cpn.phone_number

                if phone.id not in phone_data:
                    phone_data[phone.id] = {
                        'phone': phone,
                        'children': set(),
                    }

                phone_data[phone.id]['children'].add(cpn.child.name)

            data = []

            for item in phone_data.values():
                phone = item['phone']

                clean_number = phone_regex.sub('', phone.value)

                if clean_number.startswith('0'):
                    clean_number = '+20' + clean_number[1:]
                elif not clean_number.startswith('+'):
                    clean_number = '+' + clean_number

                data.append({
                    'value': phone.value,
                    'children_names': ', '.join(sorted(item['children'])),
                    'whatsapp_link': f'https://wa.me/{clean_number}',
                    'created': phone.created,
                })

            return libs.send_csv_file_response(
                data,
                'phone_numbers.csv',
                ['value', 'children_names', 'whatsapp_link', 'created'],
                'هتلاقي هنا أرقام تليفونات الأطفال المرتبطين بفواتير الفروع اللي اخترتها، خلال الفترة اللي حددتها.',
            )
        
        elif type == 'products_sales':
            data = []
            products_sales = {}
            query    = models.ProductBill.objects.filter(bill__branch__in = branches) if branches != ['all'] else models.ProductBill.objects.all()
            
            if is_date_range   and   start_date == end_date:
                query = libs.get_all_instances_in_a_day_query(query, start_date)
            elif is_date_range:
                query = libs.get_all_instances_in_a_date_range_query(query, start_date, end_date)
            
            for record in query:
                for pbp in record.products.all():
                    product = pbp.product_object
                    if not product:
                        continue 
                    products_sales[product.name] = products_sales.get(product.name, 0) + pbp.quantity
            data.append(products_sales)
            return libs.send_csv_file_response(data, 'products_sales.csv', description='هتلاقي هنا إجمالي الكميات اللي اتباعت من كل منتج في الفروع اللي اخترتها، خلال الفترة اللي حددتها.')
        
        
        elif type == 'bills_children_count':
            data = []
            bills_children_count = {}
            query    = models.Bill.objects.filter(branch__in = branches) if branches != ['all'] else models.Bill.objects.all()
            
            if is_date_range   and   start_date == end_date:
                query = libs.get_all_instances_in_a_day_query(query, start_date)
            elif is_date_range:
                query = libs.get_all_instances_in_a_date_range_query(query, start_date, end_date)
            
            for record in query:
                key = str(record.children_count) + " children"
                bills_children_count[key] = bills_children_count.get(key, 0) + 1
            data.append(bills_children_count)
            return libs.send_csv_file_response(data, 'children_count.csv', description='هتلاقي هنا عدد الفواتير، متقسّم حسب عدد الأطفال الموجودين في كل فاتورة.')
        
        
        elif type == 'discounts':
            data = []
            dicount_bills_count = {}
            discount_query = models.Discount.objects.all()
            for discount in discount_query:
                bills_query = discount.discount_bills_set.all()
                bills_query = bills_query.filter(branch__in = branches) if branches != ['all'] else bills_query
                if is_date_range   and   start_date == end_date:
                    bills_query = libs.get_all_instances_in_a_day_query(bills_query, start_date)
                elif is_date_range:
                    bills_query = libs.get_all_instances_in_a_date_range_query(bills_query, start_date, end_date)
                dicount_bills_count[discount.name] = dicount_bills_count.get(discount.name, 0) + bills_query.count()
            data.append(dicount_bills_count)  
            return libs.send_csv_file_response(data, 'discounts.csv', description='هتلاقي هنا عدد الفواتير اللي استخدمت كل خصم في الفروع اللي اخترتها، خلال الفترة اللي حددتها.')
        
        elif type == 'current_material_quantities':
            branch_material_query = models.BranchMaterial.objects.all()
            branch_material_query = branch_material_query.filter(branch__in = branches) if branches != ['all'] else branch_material_query

            merged_data = {}
            for branch_material in branch_material_query:
                name = branch_material.material.name
                merged_data[name] = merged_data.get(name, 0) + branch_material.available_units

            data = [{'name': k, 'available_units': v} for k, v in merged_data.items()]
            return libs.send_csv_file_response(data, 'current_material_quantities.csv', ['name', 'available_units'], 'هتلاقي هنا الكميات المتاحة دلوقتي من كل خامة في الفروع اللي اخترتها.')
                
        
        elif type == 'inactive_children':
            if not is_date_range:
                raise ValidationError(_('Start and End dates must be provided together'))

            '''memore based approach'''
            # children_query = models.Child.objects.all()
            # filtered_children = []
            
            # for child in children_query:
            #     children_bills  = child.child_bills_set.filter(branch__in = branches) if branches != ['all'] else child.child_bills_set.all()
            #     last_bill       = children_bills.order_by('-created').first()
                
            #     if not last_bill:
            #         continue
                 
            #     #filter by children who did not visit the branch within certain time
            #     if last_bill.created.date() <= start_date  or  last_bill.created.date() >= end_date:
            #         child.last_visit_date               = last_bill.created.astimezone().strftime("%Y-%m-%d %H:%M")
            #         child.last_bill_id                  = last_bill.id
            #         filtered_children.append(child)
                    
            # data = serializers.ChildSerializer(filtered_children, many = True).data
            # return libs.send_csv_file_response(data, 'inactive_children.csv', ['name', 'age', 'birth_date', 'is_blocked', 'special_needs', 'created_by', 'last_visit_date', 'created', 'last_bill_id', 'child_phone_numbers_set'])
            
            
            
            '''query based approach'''
            bill_qs = models.Bill.objects.filter(branch__in=branches) if branches != ['all'] else models.Bill.objects.all()
            
            # Subquery to get each child's last bill
            last_bill_qs = bill_qs.filter(
                children=OuterRef("pk")
            ).order_by("-created")
            
            children = (
                models.Child.objects.filter(is_blocked=False).annotate(
                    last_visit_date=Subquery(
                        last_bill_qs.values("created")[:1]
                    ),
                    last_bill_id=Subquery(
                        last_bill_qs.values("id")[:1]
                    ),
                )
                .filter(
                    last_visit_date__isnull=False,  # must have bills
                )
                .filter(
                    # INACTIVE filter
                    Q(last_visit_date__date__lte=start_date) |
                    Q(last_visit_date__date__gte=end_date)
                )
            )
            data = serializers.ChildSerializer(children, many=True).data
            return libs.send_csv_file_response(data, 'inactive_children.csv', ['name', 'age', 'birth_date', 'is_blocked', 'special_needs', 'created_by', 'last_visit_date', 'created', 'last_bill_id', 'child_phone_numbers_set'], 'هتلاقي هنا بيانات الأطفال اللي آخر زيارة ليهم كانت برّه الفترة اللي حددتها.')

            
                   
        else:
            raise ValidationError(_('Allowed values for type are ["phone_number", "products_sales", "current_material_quantities", "bills_children_count", "discounts", "inactive_children"]'))
        
Get_CsvAnalyticsFile = CsvAnalyticsFile.as_view()
    





class CsvAnalyticsAllowedTypes(APIView):
    permission_classes  = [permissions.Authenticated]
    pagination_class    = None
    
    def get(self, request):
        allowed_types = [
            'phone_number',
            'products_sales',
            'current_material_quantities',
            'bills_children_count',
            'discounts',
            'inactive_children',
        ]
        return Response(allowed_types)
        
Get_CsvAnalyticsAllowedTypes = CsvAnalyticsAllowedTypes.as_view()
