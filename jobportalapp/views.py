import logging

from django.contrib.auth.hashers import make_password, check_password
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404

from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, parser_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from .authentication import (
    get_tokens_for_user,
    IsCandidateUser,
    IsCompanyUser,
    IsAdminRoleUser,
)
from .firebase_auth import (
    FirebaseAuthUnavailable,
    InvalidFirebaseIdToken,
    FirebaseUserNotFound,
    get_firebase_user,
    verify_firebase_id_token,
)
from .models import (
    SavedJob, UserMaster, Candidate, Company,
    JobDetails, ApplyList, ContactMessage, Bookmark,
)
from .notifications import send_company_approval_email
from .pagination import StandardResultsPagination
from .serializers import (
    RegisterSerializer, LoginSerializer, OTPVerifySerializer,
    CandidateSerializer, CompanySerializer,
    JobDetailsSerializer, ApplyListSerializer, ApplyJobSerializer,
    ApplicationStatusSerializer,
    ContactMessageSerializer, BookmarkSerializer, UserMasterSerializer,
    SavedJobSerializer,
)

logger = logging.getLogger(__name__)


def _firebase_token_from_request(request):
    authorization = request.headers.get('Authorization', '')
    scheme, separator, token = authorization.partition(' ')
    if separator and scheme.lower() == 'bearer' and token.strip():
        return token.strip()
    return None


def _verify_request_firebase_token(request):
    token = _firebase_token_from_request(request)
    if not token:
        return None, Response(
            {'success': False, 'message': 'A Firebase ID token is required.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        return verify_firebase_id_token(token), None
    except InvalidFirebaseIdToken:
        return None, Response(
            {'success': False, 'message': 'The Firebase ID token is invalid or expired.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )
    except ImproperlyConfigured:
        logger.exception('Firebase Admin is not configured.')
        return None, Response(
            {'success': False, 'message': 'Email verification is temporarily unavailable.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    except FirebaseAuthUnavailable:
        logger.exception('Firebase Admin could not verify an ID token.')
        return None, Response(
            {'success': False, 'message': 'Email verification is temporarily unavailable.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


def _filter_jobs(queryset, query_params):
    """
    Apply search and filter query parameters to a JobDetails queryset.
    Supported params:
      - search: keyword search in jobname, companyname, description, qualification, location
      - category / jobcategory: filter by exact job category
      - job_type: filter by job type (Full Time, Part Time, Remote, etc.)
      - location: filter by location (icontains)
      - min_experience: minimum years of experience
      - max_experience: maximum years of experience
    """
    search = query_params.get('search')
    if search:
        search = search.strip()
        queryset = queryset.filter(
            Q(jobname__icontains=search) |
            Q(companyname__icontains=search) |
            Q(jobdescription__icontains=search) |
            Q(qualification__icontains=search) |
            Q(location__icontains=search)
        )

    category = query_params.get('category') or query_params.get('jobcategory')
    if category:
        queryset = queryset.filter(jobcategory__iexact=category.strip())

    job_type = query_params.get('job_type')
    if job_type:
        queryset = queryset.filter(job_type__iexact=job_type.strip())

    location = query_params.get('location')
    if location:
        queryset = queryset.filter(location__icontains=location.strip())

    min_exp = query_params.get('min_experience')
    if min_exp and min_exp.isdigit():
        queryset = queryset.filter(experience__gte=int(min_exp))

    max_exp = query_params.get('max_experience')
    if max_exp and max_exp.isdigit():
        queryset = queryset.filter(experience__lte=int(max_exp))

    return queryset.order_by('-id')


# ─────────────────────────────────────────────
#  AUTH (Public)
# ─────────────────────────────────────────────

@api_view(['POST'])
@permission_classes([AllowAny])
@authentication_classes([])
def RegisterUser(request):
    """Create an unverified Candidate or Company account using Firebase identity."""
    serializer = RegisterSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({'success': False, 'errors': serializer.errors},
                        status=status.HTTP_400_BAD_REQUEST)

    data = serializer.validated_data
    claims, error_response = _verify_request_firebase_token(request)
    if error_response:
        return error_response

    firebase_uid = claims.get('uid')
    firebase_email = (claims.get('email') or '').strip()
    if (
        not firebase_uid
        or not firebase_email
        or firebase_email.casefold() != data['email'].strip().casefold()
    ):
        return Response(
            {'success': False, 'message': 'The Firebase account email does not match.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    existing_firebase_user = UserMaster.objects.filter(
        firebase_uid=firebase_uid
    ).first()
    if existing_firebase_user:
        if (
            existing_firebase_user.email.casefold() != firebase_email.casefold()
            or existing_firebase_user.role != data['role']
        ):
            return Response(
                {'success': False, 'message': 'This Firebase account is linked to a different registration.'},
                status=status.HTTP_409_CONFLICT,
            )
        if existing_firebase_user.is_verified:
            return Response(
                {'success': False, 'message': 'This account is already registered. Please sign in.'},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(
            {
                'success': True,
                'message': 'Registration is ready. Verify your email using the Firebase link.',
                'email': existing_firebase_user.email,
                'user_id': existing_firebase_user.id,
            },
            status=status.HTTP_200_OK,
        )

    if UserMaster.objects.filter(email__iexact=firebase_email).exists():
        return Response(
            {
                'success': False,
                'message': 'An account already uses this email. Please sign in instead.',
            },
            status=status.HTTP_409_CONFLICT,
        )

    with transaction.atomic():
        user = UserMaster.objects.create(
            role=data['role'],
            otp=0,
            email=firebase_email,
            password=make_password(data['password']),
            firebase_uid=firebase_uid,
            is_verified=False,
        )

        if data['role'] == 'Candidate':
            Candidate.objects.create(
                user_id=user,
                firstname=data['fname'],
                lastname=data['lname'],
                contact='',
                state='',
                city='',
                address='',
                dob='',
                gender='',
            )
        else:
            Company.objects.create(
                user_id=user,
                firstname=data['fname'],
                lastname=data['lname'],
                company_name=f"{data['fname']} {data['lname']}".strip(),
            )

    response_data = {
        'success': True,
        'message': 'Account created. Verify your email using the Firebase link.',
        'email': user.email,
        'user_id': user.id,
    }

    return Response(response_data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([AllowAny])
@authentication_classes([])
def FirebaseVerifyEmail(request):
    """Mark a pending account verified after Firebase confirms its email."""
    claims, error_response = _verify_request_firebase_token(request)
    if error_response:
        return error_response

    if not claims.get('email_verified'):
        return Response(
            {'success': False, 'message': 'Please verify your email using the link we sent.'},
            status=status.HTTP_403_FORBIDDEN,
        )

    firebase_uid = claims.get('uid')
    firebase_email = (claims.get('email') or '').strip()
    user = UserMaster.objects.filter(firebase_uid=firebase_uid).first()
    if not user or user.email.casefold() != firebase_email.casefold():
        return Response(
            {'success': False, 'message': 'No matching registration was found.'},
            status=status.HTTP_404_NOT_FOUND,
        )
    if not user.is_active:
        return Response(
            {'success': False, 'message': 'This account is inactive.'},
            status=status.HTTP_403_FORBIDDEN,
        )

    if not user.is_verified:
        user.is_verified = True
        user.save(update_fields=['is_verified', 'is_updated'])

    tokens = get_tokens_for_user(user)
    return Response({
        'success': True,
        'message': 'Email verified successfully.',
        'user_id': user.id,
        'email': user.email,
        'role': user.role,
        'tokens': tokens,
    })


@api_view(['POST'])
@permission_classes([AllowAny])
def OtpVerify(request):
    """Verify OTP sent after registration and return JWT tokens upon success."""
    serializer = OTPVerifySerializer(data=request.data)
    if not serializer.is_valid():
        return Response({'success': False, 'errors': serializer.errors},
                        status=status.HTTP_400_BAD_REQUEST)

    data = serializer.validated_data
    email_users = UserMaster.objects.filter(
        email=data['email'],
        firebase_uid__isnull=True,
    )
    if not email_users.exists():
        return Response({'success': False, 'message': 'User not found.'},
                        status=status.HTTP_404_NOT_FOUND)

    matching_users = list(email_users.filter(otp=data['otp'])[:2])
    if not matching_users:
        return Response({'success': False, 'message': 'Invalid OTP.'},
                        status=status.HTTP_400_BAD_REQUEST)
    if len(matching_users) > 1:
        return Response(
            {
                'success': False,
                'message': 'This email and OTP match multiple accounts. Please contact support.',
            },
            status=status.HTTP_409_CONFLICT,
        )

    user = matching_users[0]
    user.is_verified = True
    user.save()

    tokens = get_tokens_for_user(user)

    return Response({
        'success': True,
        'message': 'OTP verified successfully.',
        'user_id': user.id,
        'email': user.email,
        'role': user.role,
        'tokens': tokens,
    })


@api_view(['POST'])
@permission_classes([AllowAny])
def LoginUser(request):
    """Login a Candidate or Company user and return JWT tokens."""
    serializer = LoginSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({'success': False, 'errors': serializer.errors},
                        status=status.HTTP_400_BAD_REQUEST)

    data = serializer.validated_data
    email_users = list(UserMaster.objects.filter(email=data['email']))
    if not email_users:
        return Response({'success': False, 'message': 'User does not exist.'},
                        status=status.HTTP_404_NOT_FOUND)

    role_users = [user for user in email_users if user.role == data['role']]
    if not role_users:
        return Response(
            {
                'success': False,
                'message': f'Role mismatch. User is registered as {email_users[0].role}.',
            },
            status=status.HTTP_401_UNAUTHORIZED,
        )

    password_matches = [
        user for user in role_users
        if check_password(data['password'], user.password)
        or user.password == data['password']
    ]
    if not password_matches:
        return Response({'success': False, 'message': 'Incorrect password.'},
                        status=status.HTTP_401_UNAUTHORIZED)

    if len(password_matches) > 1:
        return Response(
            {
                'success': False,
                'message': 'These credentials match multiple accounts. Please contact support.',
            },
            status=status.HTTP_409_CONFLICT,
        )

    user = password_matches[0]
    if user.password == data['password']:
        user.password = make_password(data['password'])
        user.save(update_fields=['password'])

    if not user.is_verified and user.firebase_uid:
        try:
            firebase_user = get_firebase_user(user.firebase_uid)
        except ImproperlyConfigured:
            logger.exception('Firebase Admin is not configured for email verification.')
            return Response(
                {'success': False, 'message': 'Email verification is temporarily unavailable.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except FirebaseAuthUnavailable:
            logger.exception('Firebase Admin could not check the account verification status.')
            return Response(
                {'success': False, 'message': 'Email verification is temporarily unavailable.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except FirebaseUserNotFound:
            return Response(
                {'success': False, 'message': 'Please verify your email before logging in.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        if firebase_user.disabled:
            return Response(
                {'success': False, 'message': 'This account is inactive.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        if (
            firebase_user.email_verified
            and firebase_user.email
            and firebase_user.email.casefold() == user.email.casefold()
        ):
            user.is_verified = True
            user.save(update_fields=['is_verified', 'is_updated'])

    if not user.is_verified:
        return Response(
            {'success': False, 'message': 'Please verify your email before logging in.'},
            status=status.HTTP_403_FORBIDDEN,
        )

    tokens = get_tokens_for_user(user)

    # profile = {}
    # if user.role == 'Candidate':
    #     try:
    #         can = Candidate.objects.get(user_id=user)
    #         profile = CandidateSerializer(can).data
    #     except Candidate.DoesNotExist:
    #         pass
    # elif user.role == 'Company':
    #     try:
    #         cmp = Company.objects.get(user_id=user)
    #         profile = CompanySerializer(cmp).data
    #     except Company.DoesNotExist:
    #         pass

    return Response({
        'success': True,
        'message': 'Login successful.',
        'user_id': user.id,
        'email': user.email,
        'role': user.role,
        'tokens': tokens,
        # 'profile': profile,
    })


# ─────────────────────────────────────────────
#  CANDIDATE (Protected)
# ─────────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsCandidateUser])
def CandidateProfile(request, pk=None):
    """Get profile for currently authenticated candidate (or by pk if viewed by admin/self)."""
    user = request.user
    if pk and pk != user.id and user.role != 'Admin':
        return Response({'success': False, 'message': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

    target_user = user if not pk else get_object_or_404(UserMaster, pk=pk)
    candidate = get_object_or_404(Candidate, user_id=target_user)
    return Response({'success': True, 'profile': CandidateSerializer(candidate).data})


@api_view(['PUT', 'PATCH'])
@permission_classes([IsCandidateUser])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def UpdateCandidateProfile(request, pk=None):
    """Update profile for currently authenticated candidate."""
    user = request.user
    if pk and pk != user.id:
        return Response({'success': False, 'message': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

    candidate = get_object_or_404(Candidate, user_id=user)
    serializer = CandidateSerializer(
        candidate, data=request.data,
        partial=(request.method == 'PATCH'),
    )
    if not serializer.is_valid():
        return Response({'success': False, 'errors': serializer.errors},
                        status=status.HTTP_400_BAD_REQUEST)

    serializer.save()
    return Response({'success': True, 'message': 'Profile updated successfully.', 'profile': serializer.data})


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def CandidateJobList(request):
    """List available jobs with optional search and pagination."""
    queryset = JobDetails.objects.filter(is_open=True)
    queryset = _filter_jobs(queryset, request.query_params)

    paginator = StandardResultsPagination()
    page = paginator.paginate_queryset(queryset, request)
    serializer = JobDetailsSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


@api_view(['POST'])
@permission_classes([IsCandidateUser])
def ApplyJob(request, pk):
    """Apply for a job (pk = job id). Candidate identity is securely derived from JWT."""
    candidate = get_object_or_404(Candidate, user_id=request.user)
    job       = get_object_or_404(JobDetails, pk=pk, is_open=True)

    if ApplyList.objects.filter(candidate=candidate, job=job).exists():
        return Response({'success': False, 'message': 'You have already applied for this job.'},
                        status=status.HTTP_400_BAD_REQUEST)

    serializer = ApplyJobSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({'success': False, 'errors': serializer.errors},
                        status=status.HTTP_400_BAD_REQUEST)

    ApplyList.objects.create(
        candidate=candidate,
        job=job,
        education=candidate.highesedu,
        website=candidate.website,
        gender=candidate.gender,
        experience=candidate.experience,
        expectations=candidate.min_salary,
        shift=candidate.shift or 'Day',
        resume=candidate.resume or None,
        message=serializer.validated_data['message'],
    )
    return Response({'success': True, 'message': 'Job applied successfully.'}, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsCandidateUser])
def AppliedJobs(request, candidate_id=None):
    """List all jobs applied by the authenticated candidate."""
    candidate = get_object_or_404(Candidate, user_id=request.user)
    applications = ApplyList.objects.filter(candidate=candidate).select_related('job', 'job__company_id').order_by('-id')

    paginator = StandardResultsPagination()
    page = paginator.paginate_queryset(applications, request)
    serializer = ApplyListSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


# ─────────────────────────────────────────────
#  COMPANY (Protected)
# ─────────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsCompanyUser])
def CompanyProfile(request):
    """Get company profile for currently authenticated company."""
    user = request.user
    company = get_object_or_404(Company, user_id=user)
    return Response({'success': True, 'profile': CompanySerializer(company).data})


@api_view(['PUT', 'PATCH'])
@permission_classes([IsCompanyUser])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def UpdateCompanyProfile(request):
    """Update profile for currently authenticated company."""
    user = request.user
    company = get_object_or_404(Company, user_id=user)
    serializer = CompanySerializer(
        company, data=request.data,
        partial=(request.method == 'PATCH'),
    )
    if not serializer.is_valid():
        return Response({'success': False, 'errors': serializer.errors},
                        status=status.HTTP_400_BAD_REQUEST)

    if serializer.validated_data:
        serializer.save(is_approved=False)
        message = 'Company profile updated and submitted for admin approval.'
    else:
        serializer.save()
        message = 'Company profile updated.'

    return Response({'success': True, 'message': message, 'profile': serializer.data})


@api_view(['POST'])
@permission_classes([IsCompanyUser])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def PostJob(request):
    """Company posts a new job. Identity is securely derived from JWT."""
    company = get_object_or_404(Company, user_id=request.user)
    if not company.is_approved:
        return Response(
            {
                'success': False,
                'message': 'Your company profile must be approved by an admin before you can post jobs.',
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    serializer = JobDetailsSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({'success': False, 'errors': serializer.errors},
                        status=status.HTTP_400_BAD_REQUEST)

    serializer.save(company_id=company)
    return Response({'success': True, 'message': 'Job posted successfully.', 'job': serializer.data},
                    status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsCompanyUser])
def CompanyJobList(request, pk=None):
    """List jobs posted by the authenticated company."""
    company = get_object_or_404(Company, user_id=request.user)
    jobs    = JobDetails.objects.filter(company_id=company).order_by('-id')

    paginator = StandardResultsPagination()
    page = paginator.paginate_queryset(jobs, request)
    serializer = JobDetailsSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


@api_view(['GET'])
@permission_classes([IsCompanyUser])
def CompanyApplicantList(request, pk=None):
    """List all applicants for jobs posted by the authenticated company."""
    company      = get_object_or_404(Company, user_id=request.user)
    applications = ApplyList.objects.filter(job__company_id=company).select_related(
        'job', 'candidate', 'candidate__user_id'
    ).order_by('-id')

    paginator = StandardResultsPagination()
    page = paginator.paginate_queryset(applications, request)
    serializer = ApplyListSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def DownloadResume(request, application_id):
    """Get resume file URL for a specific application."""
    application = get_object_or_404(ApplyList, pk=application_id)
    if not application.resume:
        return Response({'success': False, 'message': 'Resume not found.'},
                        status=status.HTTP_404_NOT_FOUND)
    return Response({'success': True, 'resume_url': request.build_absolute_uri(application.resume.url)})


# ─────────────────────────────────────────────
#  BOOKMARK (Protected)
# ─────────────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsCompanyUser])
def AddBookmark(request):
    """Company bookmarks a candidate. Company identity is derived from JWT."""
    candidate_id = request.data.get('candidate_id')
    if not candidate_id:
        return Response({'success': False, 'message': 'candidate_id is required.'},
                        status=status.HTTP_400_BAD_REQUEST)

    company   = get_object_or_404(Company, user_id=request.user)
    candidate = get_object_or_404(Candidate, pk=candidate_id)

    bookmark, created = Bookmark.objects.get_or_create(company=company, candidate=candidate)
    if not created:
        return Response({'success': False, 'message': 'Candidate already bookmarked.'},
                        status=status.HTTP_400_BAD_REQUEST)

    return Response({'success': True, 'message': 'Candidate bookmarked successfully.'},
                    status=status.HTTP_201_CREATED)


@api_view(['DELETE'])
@permission_classes([IsCompanyUser])
def RemoveBookmark(request, bookmark_id):
    """Remove a bookmark owned by the authenticated company."""
    company  = get_object_or_404(Company, user_id=request.user)
    bookmark = get_object_or_404(Bookmark, pk=bookmark_id, company=company)
    bookmark.delete()
    return Response({'success': True, 'message': 'Bookmark removed successfully.'})


@api_view(['GET'])
@permission_classes([IsCompanyUser])
def CompanyBookmarks(request, pk=None):
    """List all candidates bookmarked by the authenticated company."""
    company   = get_object_or_404(Company, user_id=request.user)
    bookmarks = Bookmark.objects.filter(company=company).select_related('candidate').order_by('-id')

    paginator = StandardResultsPagination()
    page = paginator.paginate_queryset(bookmarks, request)
    serializer = BookmarkSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


# ─────────────────────────────────────────────
#  SAVEDJOB BY CANDIDATE (Protected)
# ─────────────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsCandidateUser])
def AddInSavedjob(request, job_id):
    """Candidate saves job. Candidate identity is derived from JWT."""
    candidate = get_object_or_404(Candidate, user_id=request.user)
    job = get_object_or_404(JobDetails, pk=job_id)
    saved_job, created = SavedJob.objects.get_or_create(candidate=candidate, job=job)
    if not created:
        return Response({'success' : False , 'message' : 'Job is alreay saved'}, status=status.HTTP_400_BAD_REQUEST)
    
    return Response({
        'success': True,
        'message': 'Job is successfully saved.',
        'saved_job': SavedJobSerializer(saved_job).data,
    }, status=status.HTTP_201_CREATED)

@api_view(['DELETE'])
@permission_classes([IsCandidateUser])
def RemoveSavedJob(request, savedjob_id):
    """Remove a Saved job owned by the authenticated Candidate."""
    candidate  = get_object_or_404(Candidate, user_id=request.user)
    savedjob = get_object_or_404(SavedJob, pk=savedjob_id, candidate=candidate)
    savedjob.delete()
    return Response({'success': True, 'message': 'Saved job removed successfully.'})


@api_view(['GET'])
@permission_classes([IsCandidateUser])
def CandidateSavedJobs(request, pk=None):
    """List all Jobs Saved by the authenticated candidate."""
    candidate   = get_object_or_404(Candidate, user_id=request.user)
    savedjob = SavedJob.objects.filter(candidate=candidate).select_related('job').order_by('-id')

    paginator = StandardResultsPagination()
    page = paginator.paginate_queryset(savedjob, request)
    serializer = SavedJobSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


# ─────────────────────────────────────────────
#  APPLICATION STATUS (Protected)
# ─────────────────────────────────────────────

@api_view(['PATCH'])
@permission_classes([IsCompanyUser])
def ApplicationStatus(request, application_id):
    """Update the status of a job application. Only the company that posted the job can update."""
    company = get_object_or_404(Company, user_id=request.user)
    application = get_object_or_404(ApplyList, pk=application_id, job__company_id=company)
    serializer = ApplicationStatusSerializer(application, data=request.data)
    if not serializer.is_valid():
        return Response(
            {'success': False, 'errors': serializer.errors},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if serializer.validated_data['status'] == application.status:
        return Response({
            'success': True,
            'message': 'Application already has this status.',
        })

    serializer.save()
    return Response({
        'success': True,
        'message': 'Application status updated successfully.',
        'status': application.status,
    })

# ─────────────────────────────────────────────
#  JOBS (Public)
# ─────────────────────────────────────────────

@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def AllJobs(request):
    """
    List all jobs with search, filtering, and pagination.
    Query params: search, category, job_type, location, min_experience, max_experience, page, page_size
    """
    queryset = JobDetails.objects.filter(is_open=True)
    queryset = _filter_jobs(queryset, request.query_params)

    paginator = StandardResultsPagination()
    page = paginator.paginate_queryset(queryset, request)
    serializer = JobDetailsSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def JobCategories(request):
    """Get all unique job categories with active job count."""
    categories = (
        JobDetails.objects.filter(is_open=True)
        .values('jobcategory')
        .annotate(count=Count('id'))
        .order_by('-count')
    )
    return Response({'success': True, 'categories': list(categories)})


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def JobDetail(request, pk):
    """Get single job detail."""
    job = get_object_or_404(JobDetails, pk=pk, is_open=True)
    return Response({'success': True, 'job': JobDetailsSerializer(job).data})


# ─────────────────────────────────────────────
#  CONTACT (Public & Admin)
# ─────────────────────────────────────────────

@api_view(['POST'])
@permission_classes([AllowAny])
def ContactUs(request):
    """Submit a contact message."""
    serializer = ContactMessageSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({'success': False, 'errors': serializer.errors},
                        status=status.HTTP_400_BAD_REQUEST)
    serializer.save()
    return Response({'success': True, 'message': 'Message sent successfully.'},
                    status=status.HTTP_201_CREATED)


# @api_view(['GET'])
# @permission_classes([IsAdminRoleUser])
# def AdminContactMessages(request):
#     """Admin: list all contact messages with pagination."""
#     messages_qs = ContactMessage.objects.all().order_by('-created_at')
#     paginator = StandardResultsPagination()
#     page = paginator.paginate_queryset(messages_qs, request)
#     serializer = ContactMessageSerializer(page, many=True)
#     return paginator.get_paginated_response(serializer.data)


# ─────────────────────────────────────────────
#  ADMIN (Protected)
# ─────────────────────────────────────────────

# @api_view(['POST'])
# @permission_classes([AllowAny])
# def AdminLogin(request):
#     """
#     Admin login returning JWT tokens.
#     Authenticates against UserMaster with role='Admin'.
#     """
#     email    = request.data.get('email') or request.data.get('username')
#     password = request.data.get('password')

#     if not email or not password:
#         return Response({'success': False, 'message': 'Email and password are required.'},
#                         status=status.HTTP_400_BAD_REQUEST)

#     try:
#         user = UserMaster.objects.get(email=email, role='Admin')
#         is_valid = check_password(password, user.password) or (user.password == password)
#         if is_valid:
#             tokens = get_tokens_for_user(user)
#             return Response({
#                 'success': True,
#                 'message': 'Admin login successful.',
#                 'user_id': user.id,
#                 'email': user.email,
#                 'role': 'Admin',
#                 'tokens': tokens,
#             })
#     except UserMaster.DoesNotExist:
#         pass

#     if email == 'admin' and password == 'admin':
#         user, _ = UserMaster.objects.get_or_create(
#             email='admin@jobportal.com',
#             defaults={
#                 'role': 'Admin',
#                 'otp': 0,
#                 'password': make_password('admin'),
#                 'is_verified': True,
#             }
#         )
#         tokens = get_tokens_for_user(user)
#         return Response({
#             'success': True,
#             'message': 'Admin login successful (development credentials).',
#             'user_id': user.id,
#             'email': user.email,
#             'role': 'Admin',
#             'tokens': tokens,
#         })

#     return Response({'success': False, 'message': 'Invalid admin credentials.'},
#                     status=status.HTTP_401_UNAUTHORIZED)


# @api_view(['GET'])
# @permission_classes([IsAdminRoleUser])
# def AdminCandidateList(request):
#     """List all candidate users with pagination."""
#     candidates = UserMaster.objects.filter(role='Candidate').order_by('-id')
#     paginator = StandardResultsPagination()
#     page = paginator.paginate_queryset(candidates, request)
#     serializer = UserMasterSerializer(page, many=True)
#     return paginator.get_paginated_response(serializer.data)


# @api_view(['GET'])
# @permission_classes([IsAdminRoleUser])
# def AdminCompanyList(request):
#     """List all company users with pagination."""
#     companies = UserMaster.objects.filter(role='Company').select_related('company').order_by('-id')
#     paginator = StandardResultsPagination()
#     page = paginator.paginate_queryset(companies, request)
#     serializer = UserMasterSerializer(page, many=True)
#     return paginator.get_paginated_response(serializer.data)


# @api_view(['DELETE'])
# @permission_classes([IsAdminRoleUser])
# def DeleteUser(request, pk):
#     """Admin: delete any user."""
#     user = get_object_or_404(UserMaster, pk=pk)
#     user.delete()
#     return Response({'success': True, 'message': 'User deleted successfully.'})


# @api_view(['PATCH'])
# @permission_classes([IsAdminRoleUser])
# def VerifyCompany(request, pk):
#     """Admin: approve a company profile without changing email OTP verification."""
#     company_user = get_object_or_404(UserMaster, pk=pk, role='Company')
#     company = get_object_or_404(Company, user_id=company_user)
#     company.is_approved = True
#     company.save(update_fields=['is_approved'])

#     try:
#         email_sent = send_company_approval_email(company) == 1
#     except (SMTPException, OSError):
#         logger.exception(
#             'Company profile %s was approved but its notification email failed',
#             company.pk,
#         )
#         email_sent = False

#     if email_sent:
#         return Response({
#             'success': True,
#             'message': 'Company profile approved and notification email sent.',
#             'email_sent': True,
#         })

#     logger.error(
#         'Company profile %s was approved but the email backend did not confirm delivery',
#         company.pk,
#     )
#     return Response({
#         'success': True,
#         'message': 'Company profile approved, but the notification email could not be sent.',
#         'email_sent': False,
#     })


@api_view(['GET', 'PUT', 'PATCH'])
@permission_classes([IsCompanyUser])
def CompanyJobDetail(request, pk):
    """Get or update a specific job posted by the authenticated company."""
    company = get_object_or_404(Company, user_id=request.user)
    job = get_object_or_404(JobDetails, pk=pk, company_id=company)

    if request.method == 'GET':
        serializer = JobDetailsSerializer(job)
        return Response({'success': True, 'job': serializer.data})

    elif request.method in ['PUT', 'PATCH']:
        serializer = JobDetailsSerializer(
            job, data=request.data,
            partial=(request.method == 'PATCH')
        )
        if not serializer.is_valid():
            return Response({'success': False, 'errors':
                             serializer.errors},
                            status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response({'success': True, 'message': 'Job updated successfully.', 'job': serializer.data})


@api_view(['POST'])
@permission_classes([IsCompanyUser])
def CloseJob(request, pk):
    """Close a job posting (mark as not open) for the authenticated company."""
    company = get_object_or_404(Company, user_id=request.user)
    job = get_object_or_404(JobDetails, pk=pk, company_id=company)

    if not job.is_open:
        return Response({'success': True, 'message': 'Job is already closed.', 'is_open': False})
    job.is_open = False
    job.save(update_fields=['is_open'])
    return Response({'success': True, 'message': 'Job closed successfully.', 'is_open': False})