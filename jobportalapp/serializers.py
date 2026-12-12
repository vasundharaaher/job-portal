from rest_framework import serializers
from .models import (
    UserMaster, Candidate, Company,
    JobDetails, ApplyList, ContactMessage, Bookmark, SavedJob
)
from .validators import validate_image_file, validate_resume_file


class UserMasterSerializer(serializers.ModelSerializer):
    company_profile_approved = serializers.SerializerMethodField()

    class Meta:
        model = UserMaster
        fields = [
            'id', 'email', 'role', 'is_active', 'is_verified',
            'company_profile_approved', 'is_created', 'is_updated',
        ]
        read_only_fields = ['id', 'is_created', 'is_updated']

    def get_company_profile_approved(self, obj):
        if obj.role != 'Company':
            return None
        try:
            return obj.company.is_approved
        except Company.DoesNotExist:
            return False


class RegisterSerializer(serializers.Serializer):
    fname     = serializers.CharField(max_length=50)
    lname     = serializers.CharField(max_length=50)
    email     = serializers.EmailField()
    password  = serializers.CharField(max_length=128, write_only=True)
    cpassword = serializers.CharField(max_length=128, write_only=True)
    role      = serializers.ChoiceField(choices=['Candidate', 'Company'])

    def validate(self, data):
        if data['password'] != data['cpassword']:
            raise serializers.ValidationError("Passwords do not match.")
        return data


class LoginSerializer(serializers.Serializer):
    email    = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    role     = serializers.ChoiceField(choices=['Candidate', 'Company'])


class OTPVerifySerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp   = serializers.IntegerField()


class CandidateSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user_id.email", read_only=True)
    profile_pic = serializers.ImageField(required=False, allow_null=True, validators=[validate_image_file])
    resume = serializers.FileField(
        required=False,
        allow_null=True,
        validators=[validate_resume_file],
    )

    class Meta:
        model = Candidate
        fields = '__all__'
        read_only_fields = ['user_id']


class CompanySerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user_id.email', read_only=True)
    logo_pic = serializers.ImageField(required=False, allow_null=True, validators=[validate_image_file])

    class Meta:
        model = Company
        fields = '__all__'
        read_only_fields = ['user_id', 'is_approved']


class JobDetailsSerializer(serializers.ModelSerializer):
    company_logo = serializers.ImageField(
        source='company_id.logo_pic',
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = JobDetails
        fields = [
            'id', 'company_id', 'company_logo', 'jobname', 'companyname',
            'companyaddress', 'jobdescription', 'qualification',
            'responsibilties', 'location', 'companywebsite', 'companyemail',
            'companycontact', 'salarypackage', 'experience', 'job_type',
            'jobcategory', 'is_open',
        ]
        read_only_fields = ['company_id', 'is_open']


class ApplyListSerializer(serializers.ModelSerializer):
    job_name     = serializers.CharField(source='job.jobname', read_only=True)
    company_name = serializers.CharField(source='job.companyname', read_only=True)
    candidate_name = serializers.SerializerMethodField()
    candidate_email = serializers.EmailField(source='candidate.user_id.email', read_only=True)
    candidate_contact = serializers.CharField(source='candidate.contact', read_only=True)

    class Meta:
        model = ApplyList
        fields = '__all__'
        read_only_fields = ['candidate', 'job', 'status']

    def get_candidate_name(self, obj):
        return f"{obj.candidate.firstname} {obj.candidate.lastname}".strip()


class ApplicationStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = ApplyList
        fields = ['status']


class ApplyJobSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=2000, trim_whitespace=True)


class ContactMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactMessage
        fields = '__all__'
        read_only_fields = ['id', 'created_at']


class BookmarkSerializer(serializers.ModelSerializer):
    candidate_name = serializers.SerializerMethodField()
    company_name   = serializers.CharField(source='company.company_name', read_only=True)

    class Meta:
        model = Bookmark
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'company', 'candidate']

    def get_candidate_name(self, obj):
        return f"{obj.candidate.firstname} {obj.candidate.lastname}"


class SavedJobSerializer(serializers.ModelSerializer):
    job_id = serializers.PrimaryKeyRelatedField(
        source="job",
        queryset=JobDetails.objects.all(),
    )
    company_name = serializers.CharField(source='job.companyname', read_only=True)
    job_name   = serializers.CharField(source='job.jobname', read_only=True)


    class Meta:
        model = SavedJob
        fields = ['id', 'job_id', 'job_name', 'company_name', 'created_at']
        read_only_fields = ['id', 'created_at', 'job_name', 'company_name']

