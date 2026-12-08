# Job Portal — Django REST Framework Backend

A production-ready, clean, and secure RESTful backend API for an online Job Portal platform. Built with **Django 5**, **Django REST Framework (DRF)**, and **SimpleJWT**.

---

## 🚀 Features

- **JWT Authentication:** Secure user authentication using Bearer tokens (access + refresh) with automatic role extraction (`Candidate`, `Company`, `Admin`).
- **Password Security:** All passwords hashed with PBKDF2 (`make_password`).
- **Zero-IDOR Design:** Candidate and Company actions are strictly bound to `request.user` extracted from verified JWT tokens.
- **Search, Filtering & Pagination:** Full keyword search, category, location, and experience filtering with customizable page sizes.
- **File Upload Validation:** Validation for resumes (PDF, DOC, DOCX up to 5MB) and profile/logo images (JPG, PNG, WEBP up to 3MB).
- **Database Support:** Instant local development with **SQLite**, plus **MySQL** and PostgreSQL deployment configurations.
- **Django Admin:** Fully registered admin panel with search, filters, and list displays.
- **Comprehensive Unit Tests:** 100% passing test suite.

---

## 🛠️ Quickstart

### 1. Configure Environment
Copy `.env.example` to `.env` (already pre-configured for SQLite development):
```bash
cp .env.example .env
```
Generate a private development key:
```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```
Set the generated value as `SECRET_KEY` in your local `.env` file before
starting Django. The example file intentionally contains no secret key. Keep
`.env` private and never paste credentials or real user data into this README.

### 2. Run Database Migrations
```bash
python manage.py migrate
```

### 3. Create Superuser (Optional)
```bash
python manage.py createsuperuser
```

### 4. Run the Development Server
```bash
python manage.py runserver
```
The server will start at: `http://127.0.0.1:8000`

---

## 🗄️ Switching to MySQL for Deployment

To use a local MySQL server, update your `.env` file:
```dotenv
DB_ENGINE=mysql
DB_NAME=jobportal_db_final
DB_USER=root
DB_PASSWORD=your_password
DB_HOST=localhost
DB_PORT=3306
```
Then run:
```bash
python manage.py migrate
```

For a free hosted MySQL-compatible database, TiDB Cloud Starter currently
offers a monthly free quota. TiDB is MySQL-protocol compatible, but it is not
Oracle MySQL; review its [plan quotas](https://docs.pingcap.com/tidbcloud/select-cluster-tier/)
and [compatibility limitations](https://docs.pingcap.com/tidbcloud/serverless-limitations/)
before relying on it.

## 🚀 Free-tier deployment

One workable split deployment is **Cloudflare Pages** for the React site,
**Render** for the Django API, **TiDB Cloud Starter** for a MySQL-compatible
database, and **Cloudinary** for uploaded resumes and images. The frontend and
backend are separate GitHub repositories, so create one hosting service from
each repository. Free plans have usage limits and can change. Render's free
web service spins down after 15 minutes without traffic and has an ephemeral
filesystem; do not rely on SQLite or local `media/` for deployed user data.
See the current
[Render free plan limitations](https://render.com/docs/free),
[TiDB Cloud Starter quotas](https://docs.pingcap.com/tidbcloud/select-cluster-tier/), and
[Cloudinary plans](https://cloudinary.com/pricing).

Before starting, commit and push the deployment changes to both GitHub
repositories. The frontend and backend stay in their own repositories, but
follow this sequence as one coordinated deployment.

### 1. Deploy the database

Create a MySQL-compatible TiDB Cloud Starter instance. In TiDB's Connect
dialog, save the host, port, database name, user name, and generated password.
The Starter service requires TLS. For a Render Debian environment, set
`DB_SSL_CA=/etc/ssl/certs/ca-certificates.crt`. Keep the credentials private.
TiDB is MySQL-protocol compatible, but not Oracle MySQL. If you have a
different hosted MySQL server, use its connection details instead. TiDB's
public endpoint also requires your Render service's outbound IP range to be
allowed by the TiDB firewall; add it before the backend migration runs.

### 2. Deploy the API

Create a Render **Web Service** from the `job-portal` GitHub repository with:

- Root directory: leave blank (the repository itself is the backend root)
- Build command: `pip install -r requirements.txt && python manage.py collectstatic --noinput`
- Start command: `python manage.py migrate && gunicorn jobportal.wsgi:application --bind 0.0.0.0:$PORT`

Set these Render environment variables (replace the example domains). Remove
any old `DATABASE_URL` variable from Render; when set, it takes precedence
over the MySQL settings.

```text
SECRET_KEY=<a newly generated, private Django secret>
DEBUG=False
ALLOWED_HOSTS=<your-render-service>.onrender.com
DB_ENGINE=mysql
DB_NAME=<database name from TiDB>
DB_USER=<user name from TiDB>
DB_PASSWORD=<generated TiDB password>
DB_HOST=<host from TiDB>
DB_PORT=<port from TiDB, typically 4000>
DB_SSL_CA=/etc/ssl/certs/ca-certificates.crt
CORS_ALLOW_ALL=False
CORS_ALLOWED_ORIGINS=https://<your-pages-site>.pages.dev
CSRF_TRUSTED_ORIGINS=https://<your-render-service>.onrender.com
SECURE_SSL_REDIRECT=True
SECURE_HSTS_SECONDS=31536000
CLOUDINARY_URL=<Cloudinary connection URL>
EMAIL_BACKEND=anymail.backends.resend.EmailBackend
RESEND_API_KEY=<Resend sending API key>
DEFAULT_FROM_EMAIL=<sender address on your verified Resend domain>
```

Generate a secret locally with:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Render Free blocks outbound SMTP ports, so use Resend's HTTPS API rather than
Gmail SMTP. Create a Resend account, verify a sending domain, and create an API
key with sending permission. Resend's free plan has daily and monthly
quotas; see its current [pricing](https://resend.com/pricing). Never commit
the API key. Gmail SMTP remains suitable for local development, but not for a
Render Free web service.
Create a Django admin account after deployment using the Render Shell:

```bash
python manage.py createsuperuser
```

Cloudinary is optional in local development. For deployment, configure
`CLOUDINARY_URL` so user uploads survive service restarts and deploys.

### 3. Deploy the frontend

Create a Cloudflare Pages project from the `jobportal-ui` GitHub repository:

- Root directory: leave blank (the repository itself is the frontend root)
- Build command: `npm run build`
- Build output directory: `dist`
- Environment variable: `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api`

The `public/_redirects` file routes frontend paths to the React app, so direct
links and page refreshes continue to work. After the first frontend deploy,
update `CORS_ALLOWED_ORIGINS` on Render to the actual Pages URL and redeploy
the API.

### 4. Verify

Open the frontend and test registration/OTP delivery, login, job listing, an
upload, and the admin site at
`https://<your-render-service>.onrender.com/admin/`. Confirm that all
production environment variables are set in the hosting dashboard, not in
committed `.env` files.

## ✉️ Configure Email OTP

For local development, the API can send verification codes through Gmail
SMTP. Enable 2-Step Verification and create a Google App Password. Set
`EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, and `DEFAULT_FROM_EMAIL` in your
local `.env`; do not use your regular Gmail password or commit `.env`.

For a Render Free deployment, SMTP ports are blocked. Use Resend's HTTPS API:
verify a sender domain, create a sending API key, then set
`EMAIL_BACKEND=anymail.backends.resend.EmailBackend`,
`RESEND_API_KEY`, and `DEFAULT_FROM_EMAIL` in Render's environment settings.
The sender address must belong to a domain verified in Resend.

Registration sends the OTP to the supplied email address. If email delivery
fails, registration is rolled back and the API returns `503`; try again after
checking the email provider settings. Email addresses must be verified before
login. Provider quotas and recipient restrictions may apply.

## Django Admin Workflows

In Django admin, select companies from the **Companies** list and choose
**Approve selected company profiles** to approve their profiles. This is
separate from email OTP verification. Company accounts can post jobs only
after their profile is approved; changing profile details returns it to
pending approval. The approval notification is sent using the configured
email settings. Open a contact message to compose a reply, then choose
**Save and send reply**. The reply and send time are saved with the message.
Email settings must be configured as described above for emails to be delivered.

---

## 📚 API Endpoints Reference

### 🔐 Authentication (`/api/auth/`)
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `POST` | `/api/auth/register/` | Register Candidate or Company | None |
| `POST` | `/api/auth/otp-verify/` | Verify OTP & receive JWT tokens | None |
| `POST` | `/api/auth/login/` | Login with email/password & receive tokens | None |
| `POST` | `/api/auth/token/refresh/` | Refresh access token using refresh token | None |

### 💼 Jobs (`/api/jobs/`)
| Method | Endpoint | Description | Query Parameters |
|---|---|---|---|
| `GET` | `/api/jobs/` | List all jobs (paginated) | `search`, `category`, `job_type`, `location`, `min_experience`, `max_experience`, `page`, `page_size` |
| `GET` | `/api/jobs/categories/` | List all categories with counts | None |
| `GET` | `/api/jobs/<id>/` | Get detailed job information | None |

### 👤 Candidate (`/api/candidate/`)
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/candidate/profile/` | Get current candidate profile | Candidate Token |
| `PATCH` | `/api/candidate/profile/update/` | Update profile / upload avatar | Candidate Token |
| `POST` | `/api/jobs/<job_id>/apply/` | Apply to job with a message; profile details are included automatically | Candidate Token |
| `GET` | `/api/candidate/applied-jobs/` | List applied jobs, including status | Candidate Token |

### 🏢 Company (`/api/company/`)
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/company/profile/` | Get current company profile | Company Token |
| `PATCH` | `/api/company/profile/update/` | Update company profile & logo | Company Token |
| `POST` | `/api/company/jobs/post/` | Post a new job | Company Token |
| `GET` | `/api/company/jobs/` | List jobs posted by company | Company Token |
| `GET`, `PUT`, `PATCH` | `/api/company/jobs/<id>/` | View or edit an owned job | Company Token |
| `POST` | `/api/company/jobs/<id>/close/` | Close an owned job without deleting applications | Company Token |
| `GET` | `/api/company/applicants/` | View applicants for company's jobs | Company Token |
| `PATCH` | `/api/company/applications/<id>/status/` | Update status (`Applied`, `Reviewing`, `Shortlisted`, `Rejected`, `Hired`) | Company Token |
| `POST` | `/api/bookmarks/add/` | Bookmark candidate (`candidate_id`) | Company Token |
| `GET` | `/api/company/bookmarks/` | List bookmarked candidates | Company Token |
| `DELETE` | `/api/bookmarks/<id>/remove/` | Remove candidate bookmark | Company Token |

### ✉️ Contact 
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `POST` | `/api/contact/` | Submit contact inquiry | None |
<!-- | `POST` | `/api/admin/login/` | Admin login | None |
| `GET` | `/api/admin/candidates/` | List all candidate users | Admin Token |
| `GET` | `/api/admin/companies/` | List all company users | Admin Token |
| `GET` | `/api/admin/contact-messages/` | View contact messages | Admin Token |
| `PATCH` | `/api/admin/companies/<id>/verify/` | Approve a company profile | Admin Token |
| `DELETE` | `/api/admin/users/<id>/delete/` | Delete user account | Admin Token | -->

---

## 🧪 Running Unit Tests
```bash
python manage.py test
```
All unit tests run inside an isolated test database and verify authentication, permissions, file validation, filtering, job management, and applications.
