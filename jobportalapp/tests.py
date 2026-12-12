import io
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.hashers import check_password
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from .models import UserMaster, Candidate, Company, JobDetails, ApplyList, SavedJob


class JobPortalAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Register a test company
        self.company_user = UserMaster.objects.create(
            email='techcorp@example.com',
            role='Company',
            otp=123456,
            password='hashed_dummy_password',
            is_verified=True,
        )
        self.company = Company.objects.create(
            user_id=self.company_user,
            is_approved=True,
            firstname='Alice',
            lastname='Smith',
            company_name='TechCorp',
            city='New York',
        )

        # Register a test candidate
        self.candidate_user = UserMaster.objects.create(
            email='dev@example.com',
            role='Candidate',
            otp=654321,
            password='hashed_dummy_password',
            is_verified=True,
        )
        self.candidate = Candidate.objects.create(
            user_id=self.candidate_user,
            firstname='Bob',
            lastname='Johnson',
            city='Boston',
        )

        # Create a test job
        self.job = JobDetails.objects.create(
            company_id=self.company,
            jobname='Senior Python Developer',
            companyname='TechCorp',
            companyaddress='123 Wall St',
            jobdescription='Build scalable APIs using Django and DRF.',
            qualification='B.Tech/BS in CS',
            responsibilties='Develop microservices',
            location='New York',
            companywebsite='https://techcorp.com',
            companyemail='jobs@techcorp.com',
            companycontact='1234567890',
            salarypackage='$120,000 - $140,000',
            experience=4,
            job_type='Full Time',
            jobcategory='IT',
        )

    # ── Auth & Security Tests ─────────────────────────────────────────────────

    def test_registration_hashes_password(self):
        payload = {
            'fname': 'David',
            'lname': 'Miller',
            'email': 'david@example.com',
            'password': 'StrongPassword123!',
            'cpassword': 'StrongPassword123!',
            'role': 'Candidate',
        }
        with patch(
            'jobportalapp.views.verify_firebase_id_token',
            return_value={
                'uid': 'firebase-candidate-uid',
                'email': 'david@example.com',
                'email_verified': False,
            },
        ):
            res = self.client.post(
                '/api/auth/register/',
                payload,
                format='json',
                HTTP_AUTHORIZATION='Bearer firebase-id-token',
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res.data['success'])

        user = UserMaster.objects.get(email='david@example.com')
        # Ensure password is not stored in plaintext
        self.assertNotEqual(user.password, 'StrongPassword123!')
        self.assertTrue(check_password('StrongPassword123!', user.password))
        self.assertFalse(user.is_verified)
        self.assertEqual(user.firebase_uid, 'firebase-candidate-uid')
        self.assertEqual(user.otp, 0)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(user.candidate.contact, '')

    def test_registration_requires_firebase_id_token(self):
        response = self.client.post('/api/auth/register/', {
            'fname': 'Sam',
            'lname': 'Taylor',
            'email': 'sam@example.com',
            'password': 'StrongPassword123!',
            'cpassword': 'StrongPassword123!',
            'role': 'Candidate',
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(UserMaster.objects.filter(email='sam@example.com').exists())

    @patch(
        'jobportalapp.views.verify_firebase_id_token',
        return_value={
            'uid': 'firebase-company-uid',
            'email': 'company-signup@example.com',
            'email_verified': False,
        },
    )
    def test_company_registration_creates_initial_company_profile(self, verify_token_mock):
        response = self.client.post(
            '/api/auth/register/',
            {
                'fname': 'Taylor',
                'lname': 'Reed',
                'email': 'company-signup@example.com',
                'password': 'StrongPassword123!',
                'cpassword': 'StrongPassword123!',
                'role': 'Company',
            },
            format='json',
            HTTP_AUTHORIZATION='Bearer firebase-id-token',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        company_user = UserMaster.objects.get(email='company-signup@example.com')
        self.assertEqual(company_user.company.company_name, 'Taylor Reed')
        verify_token_mock.assert_called_once_with('firebase-id-token')

    def test_firebase_verification_requires_verified_matching_token(self):
        user = UserMaster.objects.create(
            email='verified@example.com',
            role='Candidate',
            otp=0,
            password='hashed',
            firebase_uid='verified-firebase-uid',
        )
        Candidate.objects.create(
            user_id=user,
            firstname='First',
            lastname='Last',
            contact='',
            state='',
            city='',
            address='',
            dob='',
            gender='',
        )

        with patch(
            'jobportalapp.views.verify_firebase_id_token',
            return_value={
                'uid': 'verified-firebase-uid',
                'email': 'verified@example.com',
                'email_verified': False,
            },
        ):
            unverified_response = self.client.post(
                '/api/auth/firebase/verify-email/',
                {},
                format='json',
                HTTP_AUTHORIZATION='Bearer firebase-id-token',
            )
        self.assertEqual(unverified_response.status_code, status.HTTP_403_FORBIDDEN)
        user.refresh_from_db()
        self.assertFalse(user.is_verified)

        with patch(
            'jobportalapp.views.verify_firebase_id_token',
            return_value={
                'uid': 'verified-firebase-uid',
                'email': 'verified@example.com',
                'email_verified': True,
            },
        ):
            verified_response = self.client.post(
                '/api/auth/firebase/verify-email/',
                {},
                format='json',
                HTTP_AUTHORIZATION='Bearer firebase-id-token',
            )
        self.assertEqual(verified_response.status_code, status.HTTP_200_OK)
        self.assertIn('access', verified_response.data['tokens'])
        user.refresh_from_db()
        self.assertTrue(user.is_verified)

    def test_legacy_otp_cannot_bypass_firebase_email_verification(self):
        user = UserMaster.objects.create(
            email='firebase-pending@example.com',
            role='Candidate',
            otp=0,
            password='hashed',
            firebase_uid='pending-firebase-uid',
        )

        response = self.client.post(
            '/api/auth/otp-verify/',
            {'email': user.email, 'otp': 0},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        user.refresh_from_db()
        self.assertFalse(user.is_verified)

    @patch(
        'jobportalapp.views.get_firebase_user',
        return_value=SimpleNamespace(
            email_verified=True,
            email='linkverified@example.com',
            disabled=False,
        ),
    )
    def test_login_completes_firebase_verification_after_email_link(self, get_user_mock):
        from django.contrib.auth.hashers import make_password
        user = UserMaster.objects.create(
            email='linkverified@example.com',
            role='Candidate',
            otp=0,
            password=make_password('CandidatePass123!'),
            firebase_uid='linkverified-firebase-uid',
        )
        Candidate.objects.create(
            user_id=user,
            firstname='A',
            lastname='B',
            contact='',
            state='',
            city='',
            address='',
            dob='',
            gender='',
        )

        response = self.client.post('/api/auth/login/', {
            'email': user.email,
            'password': 'CandidatePass123!',
            'role': 'Candidate',
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('tokens', response.data)
        get_user_mock.assert_called_once_with('linkverified-firebase-uid')
        user.refresh_from_db()
        self.assertTrue(user.is_verified)

    def test_unverified_user_cannot_log_in(self):
        from django.contrib.auth.hashers import make_password
        user = UserMaster.objects.create(
            email='unverified@example.com',
            role='Candidate',
            otp=123456,
            password=make_password('CandidatePass123!'),
        )
        Candidate.objects.create(user_id=user, firstname='A', lastname='B')

        response = self.client.post('/api/auth/login/', {
            'email': user.email,
            'password': 'CandidatePass123!',
            'role': 'Candidate',
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn('tokens', response.data)

    def test_company_profile_is_available_through_self_route(self):
        from .authentication import get_tokens_for_user
        tokens = get_tokens_for_user(self.company_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        response = self.client.get('/api/company/profile/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['profile']['email'], self.company_user.email)

        id_route = self.client.get(f'/api/company/{self.company_user.id}/profile/')
        self.assertEqual(id_route.status_code, status.HTTP_404_NOT_FOUND)

    def test_company_profile_update_uses_self_route(self):
        from .authentication import get_tokens_for_user
        tokens = get_tokens_for_user(self.company_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        response = self.client.patch(
            '/api/company/profile/update/',
            {'city': 'Seattle', 'email': 'changed@example.com'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.company.refresh_from_db()
        self.assertEqual(self.company.city, 'Seattle')
        self.company_user.refresh_from_db()
        self.assertEqual(self.company_user.email, 'techcorp@example.com')
        id_route = self.client.patch(
            f'/api/company/{self.company_user.id}/profile/update/',
            {'city': 'Portland'},
            format='json',
        )
        self.assertEqual(id_route.status_code, status.HTTP_404_NOT_FOUND)

    def test_otp_verification_issues_tokens(self):
        user = UserMaster.objects.create(
            email='verify_me@example.com',
            role='Candidate',
            otp=998877,
            password='hash',
        )
        Candidate.objects.create(user_id=user, firstname='V', lastname='U')

        res = self.client.post('/api/auth/otp-verify/', {'email': 'verify_me@example.com', 'otp': 998877}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('tokens', res.data)
        self.assertIn('access', res.data['tokens'])

        user.refresh_from_db()
        self.assertTrue(user.is_verified)

    def test_otp_verification_uses_otp_to_resolve_duplicate_emails(self):
        first_user = UserMaster.objects.create(
            email='duplicate@example.com',
            role='Candidate',
            otp=111111,
            password='first-hash',
        )
        second_user = UserMaster.objects.create(
            email='duplicate@example.com',
            role='Company',
            otp=222222,
            password='second-hash',
        )

        response = self.client.post(
            '/api/auth/otp-verify/',
            {'email': 'duplicate@example.com', 'otp': 222222},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['user_id'], second_user.id)
        first_user.refresh_from_db()
        second_user.refresh_from_db()
        self.assertFalse(first_user.is_verified)
        self.assertTrue(second_user.is_verified)

    def test_otp_verification_reports_ambiguous_duplicate_credentials(self):
        UserMaster.objects.create(
            email='duplicate@example.com',
            role='Candidate',
            otp=111111,
            password='first-hash',
        )
        UserMaster.objects.create(
            email='duplicate@example.com',
            role='Company',
            otp=111111,
            password='second-hash',
        )

        response = self.client.post(
            '/api/auth/otp-verify/',
            {'email': 'duplicate@example.com', 'otp': 111111},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertNotIn('tokens', response.data)

    def test_login_returns_jwt_tokens(self):
        from django.contrib.auth.hashers import make_password
        self.candidate_user.password = make_password('CandidatePass123!')
        self.candidate_user.save()

        res = self.client.post('/api/auth/login/', {
            'email': 'dev@example.com',
            'password': 'CandidatePass123!',
            'role': 'Candidate',
        }, format='json')

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('tokens', res.data)
        self.assertIn('access', res.data['tokens'])
        self.assertEqual(res.data['role'], 'Candidate')

    def test_login_uses_role_and_password_to_resolve_duplicate_emails(self):
        from django.contrib.auth.hashers import make_password
        candidate_user = UserMaster.objects.create(
            email='duplicate@example.com',
            role='Candidate',
            otp=111111,
            password=make_password('CandidatePass123!'),
            is_verified=True,
        )
        UserMaster.objects.create(
            email='duplicate@example.com',
            role='Company',
            otp=222222,
            password=make_password('CompanyPass123!'),
            is_verified=True,
        )

        response = self.client.post('/api/auth/login/', {
            'email': 'duplicate@example.com',
            'password': 'CandidatePass123!',
            'role': 'Candidate',
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['user_id'], candidate_user.id)

    def test_login_reports_ambiguous_duplicate_credentials(self):
        from django.contrib.auth.hashers import make_password
        for _ in range(2):
            UserMaster.objects.create(
                email='duplicate@example.com',
                role='Candidate',
                otp=111111,
                password=make_password('CandidatePass123!'),
                is_verified=True,
            )

        response = self.client.post('/api/auth/login/', {
            'email': 'duplicate@example.com',
            'password': 'CandidatePass123!',
            'role': 'Candidate',
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertNotIn('tokens', response.data)

    # ── Job Search & Filtering Tests ──────────────────────────────────────────

    def test_jobs_list_with_search_and_filter(self):
        # Match by search
        res = self.client.get('/api/jobs/?search=Python')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['count'], 1)

        # Match by category
        res = self.client.get('/api/jobs/?category=IT')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['count'], 1)

        # Filter with non-matching category
        res = self.client.get('/api/jobs/?category=Healthcare')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['count'], 0)

    def test_job_categories_endpoint(self):
        res = self.client.get('/api/jobs/categories/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data['success'])
        self.assertTrue(len(res.data['categories']) >= 1)

    # ── Permissions & Role-based Access Tests ─────────────────────────────────

    def test_candidate_cannot_post_job(self):
        from .authentication import get_tokens_for_user
        tokens = get_tokens_for_user(self.candidate_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        res = self.client.post('/api/company/jobs/post/', {'jobname': 'Hacker Job'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_company_can_post_job(self):
        from .authentication import get_tokens_for_user
        tokens = get_tokens_for_user(self.company_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        job_data = {
            'jobname': 'DevOps Engineer',
            'companyname': 'TechCorp',
            'companyaddress': '123 Wall St',
            'jobdescription': 'Manage AWS and Docker environments.',
            'qualification': 'BS Computer Science',
            'responsibilties': 'CI/CD pipeline maintenance',
            'location': 'Remote',
            'companywebsite': 'https://techcorp.com',
            'companyemail': 'jobs@techcorp.com',
            'companycontact': '1234567890',
            'salarypackage': '$130,000',
            'experience': 3,
            'job_type': 'Remote',
            'jobcategory': 'DevOps',
        }
        res = self.client.post('/api/company/jobs/post/', job_data, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertNotIn('logo', res.data['job'])
        self.assertEqual(JobDetails.objects.filter(jobname='DevOps Engineer').count(), 1)

    def test_company_job_post_rejects_multipart_uploads(self):
        from .authentication import get_tokens_for_user
        tokens = get_tokens_for_user(self.company_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        response = self.client.post(
            '/api/company/jobs/post/',
            {'jobname': 'Uploaded Job'},
            format='multipart',
        )

        self.assertEqual(response.status_code, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)

    def test_company_cannot_post_job_until_profile_is_approved(self):
        from .authentication import get_tokens_for_user
        self.company.is_approved = False
        self.company.save(update_fields=['is_approved'])
        tokens = get_tokens_for_user(self.company_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        response = self.client.post('/api/company/jobs/post/', {}, format='json')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('approved', response.data['message'])

    def test_company_profile_update_resets_admin_approval(self):
        from .authentication import get_tokens_for_user
        tokens = get_tokens_for_user(self.company_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        response = self.client.patch(
            '/api/company/profile/update/',
            {'company_name': 'Updated TechCorp', 'is_approved': True},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['profile']['is_approved'])
        self.company.refresh_from_db()
        self.assertFalse(self.company.is_approved)

    def test_company_can_edit_and_close_own_job(self):
        from .authentication import get_tokens_for_user
        tokens = get_tokens_for_user(self.company_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        detail_url = f'/api/company/jobs/{self.job.pk}/'
        response = self.client.patch(
            detail_url,
            {'jobname': 'Updated job title', 'is_open': False},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.job.refresh_from_db()
        self.assertEqual(self.job.jobname, 'Updated job title')
        self.assertTrue(self.job.is_open)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_200_OK)

        close_response = self.client.post(f'/api/company/jobs/{self.job.pk}/close/')
        self.assertEqual(close_response.status_code, status.HTTP_200_OK)
        self.job.refresh_from_db()
        self.assertFalse(self.job.is_open)

    def test_company_cannot_edit_another_companys_job(self):
        from .authentication import get_tokens_for_user
        other_user = UserMaster.objects.create(
            email='other-company@example.com',
            role='Company',
            otp=123456,
            password='hashed_dummy_password',
            is_verified=True,
        )
        Company.objects.create(
            user_id=other_user,
            firstname='Other',
            lastname='Company',
            company_name='Other Co',
            is_approved=True,
        )
        tokens = get_tokens_for_user(other_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        response = self.client.patch(
            f'/api/company/jobs/{self.job.pk}/',
            {'jobname': 'Unauthorized edit'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.job.refresh_from_db()
        self.assertEqual(self.job.jobname, 'Senior Python Developer')

    def test_closed_jobs_are_hidden_and_cannot_be_applied_to(self):
        from .authentication import get_tokens_for_user
        self.job.is_open = False
        self.job.save(update_fields=['is_open'])

        response = self.client.get('/api/jobs/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 0)
        self.assertEqual(
            self.client.get(f'/api/jobs/{self.job.pk}/').status_code,
            status.HTTP_404_NOT_FOUND,
        )

        tokens = get_tokens_for_user(self.candidate_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        apply_response = self.client.post(
            f'/api/jobs/{self.job.pk}/apply/',
            {},
            format='multipart',
        )
        self.assertEqual(apply_response.status_code, status.HTTP_404_NOT_FOUND)

    def test_public_job_detail_includes_company_logo_when_available(self):
        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                self.company.logo_pic.save(
                    'company-logo.png',
                    SimpleUploadedFile(
                        'company-logo.png',
                        b'company logo',
                        content_type='image/png',
                    ),
                    save=True,
                )

                response = self.client.get(f'/api/jobs/{self.job.id}/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('company-logo.png', response.data['job']['company_logo'])

    def test_company_can_update_application_status_without_email_notification(self):
        from .authentication import get_tokens_for_user
        application = ApplyList.objects.create(
            candidate=self.candidate,
            job=self.job,
            education='BSc',
            website='https://candidate.example.com',
            gender='Other',
            resume='resume.pdf',
        )
        tokens = get_tokens_for_user(self.company_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        response = self.client.patch(
            f'/api/company/applications/{application.pk}/status/',
            {'status': 'Shortlisted'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'Shortlisted')
        self.assertEqual(len(mail.outbox), 0)
        application.refresh_from_db()
        self.assertEqual(application.status, 'Shortlisted')

        invalid_response = self.client.patch(
            f'/api/company/applications/{application.pk}/status/',
            {'status': 'NotAStatus'},
            format='json',
        )
        self.assertEqual(invalid_response.status_code, status.HTTP_400_BAD_REQUEST)

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(self.candidate_user)['access']}"
        )
        applied_jobs = self.client.get('/api/candidate/applied-jobs/')
        self.assertEqual(applied_jobs.status_code, status.HTTP_200_OK)
        self.assertEqual(applied_jobs.data['results'][0]['status'], 'Shortlisted')

    # ── Job Application Flow ──────────────────────────────────────────────────

    def test_public_job_endpoints_allow_browsing_without_login(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer invalid')
        public_paths = [
            '/api/jobs/',
            '/api/jobs/categories/',
            f'/api/jobs/{self.job.id}/',
            '/api/candidate/jobs/',
        ]
        for path in public_paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, status.HTTP_200_OK)

        self.client.credentials()
        response = self.client.post(f'/api/jobs/{self.job.id}/apply/', {}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_candidate_applies_with_message_and_profile_details(self):
        from .authentication import get_tokens_for_user
        self.candidate.highesedu = 'Master of CS'
        self.candidate.website = 'https://bob.dev'
        self.candidate.gender = 'Male'
        self.candidate.experience = '4 years'
        self.candidate.min_salary = 130000
        self.candidate.shift = 'Night'
        self.candidate.save()

        tokens = get_tokens_for_user(self.candidate_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                profile_resume = SimpleUploadedFile(
                    name='candidate_resume.pdf',
                    content=b'%PDF-1.4 Candidate profile resume',
                    content_type='application/pdf',
                )
                profile_response = self.client.patch(
                    '/api/candidate/profile/update/',
                    {'resume': profile_resume},
                    format='multipart',
                )
                self.assertEqual(profile_response.status_code, status.HTTP_200_OK)
                self.candidate.refresh_from_db()
                saved_resume_name = self.candidate.resume.name

        apply_data = {'message': 'I am excited to apply for this role.'}
        missing_message = self.client.post(
            f'/api/jobs/{self.job.id}/apply/', {}, format='json'
        )
        self.assertEqual(missing_message.status_code, status.HTTP_400_BAD_REQUEST)

        res = self.client.post(f'/api/jobs/{self.job.id}/apply/', apply_data, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        application = ApplyList.objects.get(job=self.job, candidate=self.candidate)
        self.assertEqual(application.message, apply_data['message'])
        self.assertEqual(application.education, self.candidate.highesedu)
        self.assertEqual(application.website, self.candidate.website)
        self.assertEqual(application.gender, self.candidate.gender)
        self.assertEqual(application.experience, self.candidate.experience)
        self.assertEqual(application.expectations, self.candidate.min_salary)
        self.assertEqual(application.shift, self.candidate.shift)
        self.assertEqual(application.resume.name, saved_resume_name)

        # Applying again should be rejected (prevent duplicate applications)
        res_dup = self.client.post(f'/api/jobs/{self.job.id}/apply/', apply_data, format='json')
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)

        company_tokens = get_tokens_for_user(self.company_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {company_tokens['access']}")
        applicants = self.client.get('/api/company/applicants/')
        self.assertEqual(applicants.status_code, status.HTTP_200_OK)
        self.assertEqual(applicants.data['results'][0]['message'], apply_data['message'])
        self.assertEqual(applicants.data['results'][0]['candidate_name'], 'Bob Johnson')
        self.assertEqual(applicants.data['results'][0]['candidate_email'], self.candidate_user.email)

    def test_candidate_can_add_list_and_remove_saved_job(self):
        from .authentication import get_tokens_for_user

        tokens = get_tokens_for_user(self.candidate_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        add_response = self.client.post(
            f'/api/savedjob/{self.job.id}/add/',
            {},
            format='json',
        )
        self.assertEqual(add_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(add_response.data['saved_job']['job_id'], self.job.id)
        saved_job_id = add_response.data['saved_job']['id']
        self.assertTrue(
            SavedJob.objects.filter(
                pk=saved_job_id,
                candidate=self.candidate,
                job=self.job,
            ).exists()
        )

        list_response = self.client.get('/api/candidate/savedjob/')
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data['results'][0]['id'], saved_job_id)
        self.assertEqual(list_response.data['results'][0]['job_name'], self.job.jobname)

        remove_response = self.client.delete(
            f'/api/savedjob/{saved_job_id}/remove/'
        )
        self.assertEqual(remove_response.status_code, status.HTTP_200_OK)
        self.assertFalse(SavedJob.objects.filter(pk=saved_job_id).exists())
