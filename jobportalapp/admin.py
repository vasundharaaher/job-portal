from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied

from .models import (
    UserMaster, Candidate, Company,
    JobDetails, ApplyList, ContactMessage, Bookmark,
)


@admin.register(UserMaster)
class UserMasterAdmin(admin.ModelAdmin):
    list_display = ('id', 'email', 'role', 'get_email_verified', 'is_active', 'is_created')
    list_filter = ('role', 'is_verified', 'is_active', 'is_created')
    search_fields = ('email',)
    readonly_fields = ('is_created', 'is_updated')
    ordering = ('-id',)

    @admin.display(boolean=True, description='Email verified', ordering='is_verified')
    def get_email_verified(self, obj):
        return obj.is_verified


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    list_display = ('id', 'firstname', 'lastname', 'get_email', 'contact', 'city', 'state')
    list_filter = ('job_type', 'city', 'state', 'experience')
    search_fields = ('firstname', 'lastname', 'user_id__email', 'contact', 'city')
    ordering = ('-id',)

    @admin.display(description='Email')
    def get_email(self, obj):
        return obj.user_id.email


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'company_name', 'firstname', 'lastname', 'get_email',
        'get_is_approved', 'contact', 'city',
    )
    list_filter = ('companycategory', 'city', 'state', 'is_approved')
    search_fields = ('company_name', 'user_id__email', 'contact', 'companygstno')
    ordering = ('-id',)
    actions = ('approve_selected_companies',)
    readonly_fields = ('is_approved',)

    @admin.display(description='Email')
    def get_email(self, obj):
        return obj.user_id.email

    @admin.display(boolean=True, description='Profile approved', ordering='is_approved')
    def get_is_approved(self, obj):
        return obj.is_approved

    @admin.action(description='Approve selected company profiles')
    def approve_selected_companies(self, request, queryset):
        if not request.user.has_perm('jobportalapp.change_company'):
            raise PermissionDenied

        approved_count = queryset.filter(is_approved=False).update(is_approved=True)
        if approved_count:
            self.message_user(
                request,
                f'Approved {approved_count} company profile(s).',
                level=messages.SUCCESS,
            )
        else:
            self.message_user(
                request,
                'No pending company profiles were approved.',
                level=messages.INFO,
            )


@admin.register(JobDetails)
class JobDetailsAdmin(admin.ModelAdmin):
    list_display = ('id', 'jobname', 'companyname', 'jobcategory', 'job_type', 'location', 'experience', 'is_open')
    list_filter = ('is_open', 'jobcategory', 'job_type', 'experience', 'location')
    search_fields = ('jobname', 'companyname', 'location', 'qualification')
    ordering = ('-id',)


@admin.register(ApplyList)
class ApplyListAdmin(admin.ModelAdmin):
    list_display = ('id', 'get_candidate_name', 'get_job_name', 'status', 'experience', 'expectations', 'shift')
    list_filter = ('status', 'shift', 'gender', 'experience')
    search_fields = ('candidate__firstname', 'candidate__lastname', 'job__jobname', 'job__companyname')
    ordering = ('-id',)

    @admin.display(description='Candidate')
    def get_candidate_name(self, obj):
        return f"{obj.candidate.firstname} {obj.candidate.lastname}"

    @admin.display(description='Job')
    def get_job_name(self, obj):
        return obj.job.jobname


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'email', 'subject', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('name', 'email', 'subject', 'message')
    readonly_fields = ('created_at',)
    ordering = ('-created_at',)
    fields = ('name', 'email', 'subject', 'message', 'created_at', 'admin_reply')

    def save_model(self, request, obj, form, change):
        if change and 'admin_reply' in form.changed_data:
            obj.reply_sent_at = None
        super().save_model(request, obj, form, change)


@admin.register(Bookmark)
class BookmarkAdmin(admin.ModelAdmin):
    list_display = ('id', 'company', 'candidate', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('company__company_name', 'candidate__firstname', 'candidate__lastname')
    readonly_fields = ('created_at',)
    ordering = ('-created_at',)
