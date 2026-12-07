# Job Portal API Reference

Frontend integration guide for the Django REST API.

## Base URL

All API routes in this project start with `/api/`. Set the Postman collection's
`base_url` variable to include that prefix:

```text
Local:       http://127.0.0.1:8000/api
Deployment:  https://your-domain.com/api
```

For example, `{{base_url}}/auth/login/` resolves to
`http://127.0.0.1:8000/api/auth/login/`.

## Authentication

Registration and login are public. After registration, the user must verify
their email OTP before logging in. OTP verification and login return an access
token and a refresh token.

For protected routes, send the access token in the request header:

```http
Authorization: Bearer <access-token>
Content-Type: application/json
```

Use the correct role's token: candidate routes require a Candidate account;
company routes require a Company account. Access tokens last one day and
refresh tokens last seven days. To obtain a new access token:

```http
POST /api/auth/token/refresh/
Content-Type: application/json
```

```json
{
  "refresh": "<refresh-token>"
}
```

The refresh endpoint returns a new `access` token.

## Endpoint overview

`{job_id}`, `{application_id}`, and `{bookmark_id}` are database IDs. Replace
them with IDs returned by the API; do not hard-code the sample IDs from
Postman.

### Authentication

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `POST` | `/api/auth/register/` | Public | Create a Candidate or Company account and send its OTP by email. |
| `POST` | `/api/auth/otp-verify/` | Public | Verify the email OTP and receive JWT tokens. |
| `POST` | `/api/auth/login/` | Public | Sign in with email, password, and account role. |
| `POST` | `/api/auth/token/refresh/` | Refresh token | Exchange a refresh token for a new access token. |

#### Register

```json
{
  "fname": "Asha",
  "lname": "Patel",
  "email": "asha@example.com",
  "password": "<password>",
  "cpassword": "<same-password>",
  "role": "Candidate"
}
```

`role` must be `Candidate` or `Company`. A successful registration returns
`201` with the new `user_id` and email; it does not return tokens yet.

#### Verify OTP

```json
{
  "email": "asha@example.com",
  "otp": 123456
}
```

On success, the response includes `user_id`, `email`, `role`, and
`tokens.access` / `tokens.refresh`.

#### Login

```json
{
  "email": "asha@example.com",
  "password": "<password>",
  "role": "Candidate"
}
```

The requested role must match the account's role, and the email must already
be verified.

### Public jobs and contact

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/api/jobs/` | Public | Search and browse open jobs. |
| `GET` | `/api/jobs/categories/` | Public | List categories and counts for open jobs. |
| `GET` | `/api/jobs/{job_id}/` | Public | Get an open job's details. |
| `POST` | `/api/contact/` | Public | Send a message to the site. |

`GET /api/jobs/` supports these query parameters:

| Parameter | Description |
|---|---|
| `search` | Search job title, company, description, qualifications, and location. |
| `category` or `jobcategory` | Exact job-category match. |
| `job_type` | Exact job-type match. |
| `location` | Partial location match. |
| `min_experience` | Minimum years of experience. |
| `max_experience` | Maximum years of experience. |
| `page` | Page number. |
| `page_size` | Results per page; default 10, maximum 100. |

Job lists use a paginated response:

```json
{
  "success": true,
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "results": []
}
```

Only open jobs are listed, included in category counts, or available through
the public detail endpoint.

#### Contact message

```json
{
  "name": "Asha Patel",
  "email": "asha@example.com",
  "subject": "Question about a listing",
  "message": "I have a question about this job."
}
```

### Candidate

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/api/candidate/profile/` | Candidate | Get the signed-in candidate's profile. |
| `PUT`, `PATCH` | `/api/candidate/profile/update/` | Candidate | Update profile fields and optionally upload a profile image or resume. |
| `GET` | `/api/candidate/jobs/` | Public | Browse open jobs using the same filters as `/api/jobs/`. |
| `POST` | `/api/jobs/{job_id}/apply/` | Candidate | Apply to an open job with a message. Profile details are included automatically. |
| `GET` | `/api/candidate/applied-jobs/` | Candidate | List the signed-in candidate's applications and their statuses. |

Profile updates accept JSON or multipart form data. Candidate profile fields
include `contact`, `state`, `city`, `address`, `dob`, `gender`, `min_salary`,
`max_salary`, `job_type`, `jobcategory`, `country`, `highesedu`, `experience`,
`website`, `shift`, `jobdescription`, `profile_pic`, and `resume`. Resumes
must be PDF, DOC, or DOCX files up to 5 MB.

#### Apply to a job

Send the message as JSON:

| Field | Description |
|---|---|
| `message` | Required message for the company (up to 2,000 characters). |

The candidate identity is taken from the access token, not from a submitted
user ID. Education, website, gender, experience, salary expectation, and shift
are copied from the candidate's saved profile. The resume saved in the
candidate profile is attached to the application automatically, if available.
Duplicate applications are rejected. Closed jobs cannot be applied to.

### Company

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/api/company/profile/` | Company | Get the signed-in company's profile and approval state. |
| `PUT`, `PATCH` | `/api/company/profile/update/` | Company | Update company profile and optionally upload a logo. Profile edits require admin reapproval. |
| `POST` | `/api/company/jobs/post/` | Approved Company | Create a job posting. |
| `GET` | `/api/company/jobs/` | Company | List jobs owned by the signed-in company, including closed jobs. |
| `GET`, `PUT`, `PATCH` | `/api/company/jobs/{job_id}/` | Company | View or edit a job owned by the signed-in company. |
| `POST` | `/api/company/jobs/{job_id}/close/` | Company | Close an owned job without deleting its applications. |
| `GET` | `/api/company/applicants/` | Company | List applications to the signed-in company's jobs. |
| `PATCH` | `/api/company/applications/{application_id}/status/` | Company | Update an application status for one of the company's jobs. |
| `POST` | `/api/bookmarks/add/` | Company | Bookmark a candidate. |
| `GET` | `/api/company/bookmarks/` | Company | List candidates bookmarked by the company. |
| `DELETE` | `/api/bookmarks/{bookmark_id}/remove/` | Company | Remove one of the company's bookmarks. |

Email OTP verification (`is_verified`) is separate from company profile
approval (`is_approved`). A Company account can post jobs only after an admin
approves its profile. Company profile updates reset the approval state.

Company profile fields include `firstname`, `lastname`, `company_name`,
`state`, `city`, `contact`, `address`, `website`, `country`,
`companydscription`, `companycategory`, `companygstno`, and `logo_pic`.
`email` and `is_approved` are returned as read-only profile information.
Profile images use JPG, JPEG, PNG, or WEBP and must be no larger than 3 MB.

Job creation accepts JSON or multipart form data:

```json
{
  "jobname": "Django Developer",
  "companyname": "Example Co",
  "companyaddress": "100 Main Street",
  "jobdescription": "Build and maintain web applications.",
  "qualification": "Experience with Python and Django",
  "responsibilties": "Develop and support backend services",
  "location": "Remote",
  "companywebsite": "https://example.com",
  "companyemail": "jobs@example.com",
  "companycontact": "555-0100",
  "salarypackage": "Negotiable",
  "experience": 2,
  "job_type": "Full Time",
  "jobcategory": "Software"
}
```

The `logo` field is optional. Images must be JPG, JPEG, PNG, or WEBP and no
larger than 3 MB. The server assigns the company owner and `is_open`; clients
must not send these fields to control ownership or job visibility.

Application status accepts one of:

```json
{
  "status": "Shortlisted"
}
```

Allowed values: `Applied`, `Reviewing`, `Shortlisted`, `Rejected`, `Hired`.
Status changes do not send email notifications.

Closing a job hides it from public listings, categories, and public job
details, and prevents new applications. Existing applications remain
available to the company.

### Resume download

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/api/applications/{application_id}/resume/` | Authenticated user | Return the resume URL for an application. |

The current endpoint accepts any authenticated account token; the response
contains a media URL, so the frontend should treat it as private application
data.

Successful response:

```json
{
  "success": true,
  "resume_url": "https://your-domain.com/media/app/resume/example.pdf"
}
```

## Response and error handling

Most detail/action endpoints return a JSON object with `success` and either
`message`, `profile`, `job`, or other resource data. List endpoints return the
pagination shape shown above. Validation errors generally use HTTP `400` and
an `errors` object. Authentication failures use `401`; role/approval failures
use `403`; missing or inaccessible resource IDs return `404`. If duplicated
account records make credentials ambiguous, OTP verification and login return
`409 Conflict` rather than selecting an account arbitrarily.

## Django admin

The built-in Django admin is a browser interface at `/admin/`, not part of the
frontend API. Admin API routes are currently disabled in this project.
