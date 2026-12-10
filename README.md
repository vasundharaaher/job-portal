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
FIREBASE_PROJECT_ID=<Firebase project ID>
FIREBASE_SERVICE_ACCOUNT_JSON=<complete private service-account JSON>
```

Generate a secret locally with:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Keep `FIREBASE_SERVICE_ACCOUNT_JSON` private. Do not commit the service-account
key or place it in frontend environment variables. Firebase sends signup
verification links; Django email settings are only needed for optional admin
notifications such as company approvals and contact replies.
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
- Firebase client environment variables: `VITE_FIREBASE_API_KEY`,
  `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, and
  `VITE_FIREBASE_APP_ID`

The `public/_redirects` file routes frontend paths to the React app, so direct
links and page refreshes continue to work. After the first frontend deploy,
add the Pages hostname under Firebase Authentication's **Authorized domains**.
Update `CORS_ALLOWED_ORIGINS` on Render to the actual Pages URL and redeploy
the API.

### 4. Verify

Open the frontend and test registration/email-link verification, login, job listing, an
upload, and the admin site at
`https://<your-render-service>.onrender.com/admin/`. Confirm that all
production environment variables are set in the hosting dashboard, not in
committed `.env` files.

## ✉️ Configure free email verification

Firebase Authentication's Spark plan sends verification links from Firebase,
so signup does not require Resend or a custom sending domain. Its published
Spark quota is 1,000 address-verification emails per day; quotas and abuse
protections may change. See [Firebase Authentication limits](https://firebase.google.com/docs/auth/limits).

1. Create a Firebase project and add a Web app. Enable **Authentication >
   Sign-in method > Email/Password**.
2. In **Authentication > Settings > Authorized domains**, add the deployed
   Cloudflare Pages hostname (for example, `your-site.pages.dev`).
3. In **Project settings > Service accounts**, create a private key. In Render,
   set `FIREBASE_PROJECT_ID` to the Firebase project ID and
   `FIREBASE_SERVICE_ACCOUNT_JSON` to the complete JSON key contents. Keep this
   private key only on the backend.
4. In Cloudflare Pages, set the four `VITE_FIREBASE_*` values from the Firebase
   Web app configuration. Also set `VITE_API_BASE_URL` to the Render API URL
   ending in `/api`, then redeploy.
5. Register a test account, click Firebase's verification link, and confirm the
   app signs the user in after verification. If the link is opened on another
   device, sign in with the account password; the backend checks Firebase's
   verified status before allowing login.

This flow uses a **verification link, not a six-digit OTP**. Existing Django
accounts and Django JWT sessions remain supported. Optional Django email
notifications (such as company approvals) still need a configured email
provider; this is separate from signup verification.

## Django Admin Workflows

In Django admin, select companies from the **Companies** list and choose
**Approve selected company profiles** to approve their profiles. This is
separate from Firebase email-link verification. Company accounts can post jobs only
after their profile is approved; changing profile details returns it to
pending approval. The approval notification is sent using the configured
optional Django email settings. Open a contact message to compose a reply, then choose
**Save and send reply**. The reply and send time are saved with the message.
Email settings must be configured as described above for emails to be delivered.

---

## 📚 API Endpoints Reference

### 🔐 Authentication (`/api/auth/`)
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `POST` | `/api/auth/register/` | Create pending account using Firebase ID token | Firebase ID token |
| `POST` | `/api/auth/firebase/verify-email/` | Confirm Firebase email verification & receive JWT tokens | Firebase ID token |
| `POST` | `/api/auth/otp-verify/` | Verify a legacy OTP & receive JWT tokens | None |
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
