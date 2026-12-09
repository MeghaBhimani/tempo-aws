# Tempo — Cloud Music App

A full-stack music subscription app built on AWS. Users can register, search a music catalogue, and subscribe to tracks. Deployable on EC2, ECS Fargate, or Lambda + API Gateway.

## Features

- User registration and login with bcrypt password hashing
- Music search by artist, title, album, or year
- Subscribe and unsubscribe to tracks
- Album artwork stored in private S3 bucket, served via Flask image proxy
- Login with a signed server-side session cookie: users can only see and change their own subscriptions
- Frontend and API served from one address, so no CORS is needed
- Automated API tests (pytest + moto), no AWS account needed to run them

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python 3.12, Flask, gunicorn, nginx |
| Database | AWS DynamoDB (Login, Music, Subscription tables) |
| Storage | AWS S3 - private artwork bucket |
| Image serving | Flask `/api/image` proxy (avoids presigned URLs) |
| Auth | Signed session cookie + bcrypt password hashing |
| Deployment | EC2 / ECS Fargate / Lambda + API Gateway |
| Testing | pytest, moto (fake DynamoDB) |

## Project Structure

```
tempo-aws/
├── app.py                 # Flask REST API
├── Dockerfile             # Container definition for ECS deployment
├── requirements.txt       # Pinned app dependencies
├── requirements-dev.txt   # Test dependencies (pytest, moto)
├── .env.example           # Environment variable template
├── frontend/
│   ├── login.html
│   ├── register.html
│   └── main.html
├── tests/
│   ├── conftest.py        # Fake DynamoDB tables for each test
│   └── test_app.py        # API and security tests
└── backend/setup/
    ├── LoginCreateTable.java
    ├── MusicCreateTable.java
    ├── SubscriptionCreateTable.java
    └── load_music_data.py  # Fetches iTunes data, uploads artwork to S3, loads DynamoDB
```

## Environment Variables

| Variable | Description |
|----------|-------------|
| `FLASK_SECRET` | **Required.** Signs the session cookie. The app refuses to start without it |
| `S3_BUCKET` | S3 bucket name for artwork (private) |
| `AWS_REGION` | AWS region (default: us-east-1) |
| `COOKIE_SECURE` | `true` once the site uses HTTPS (default: `false`) |

```bash
cp .env.example .env
# Fill in your values
```

## Setup

**Prerequisites:** Python 3.12+, AWS CLI configured, DynamoDB tables created.

```bash
# Install dependencies
pip install -r requirements.txt

# Run the tests (fake DynamoDB, no AWS account needed)
pip install -r requirements-dev.txt
pytest -q

# Load music catalogue (fetches from iTunes, uploads artwork to S3)
python backend/setup/load_music_data.py

# Run locally
gunicorn -w 2 -b 127.0.0.1:5000 app:app
```

## API Endpoints

| Method | Path | Login needed | Description |
|--------|------|:---:|-------------|
| POST | `/api/register` | | Create account |
| POST | `/api/login` | | Log in and start a session |
| POST | `/api/logout` | | End the session |
| GET | `/api/me` | ✓ | Who is logged in |
| GET | `/api/query` | | Search music (title, artist, year, album) |
| GET | `/api/subscriptions` | ✓ | The logged-in user's subscriptions |
| POST | `/api/subscribe` | ✓ | Subscribe to a track |
| DELETE | `/api/unsubscribe` | ✓ | Unsubscribe from a track |
| GET | `/api/image?key=artwork/...` | | Proxy S3 artwork image |
| GET | `/health` | | Health check |

## Deployment

Three deployment options — all use the same Flask app and DynamoDB tables.

### EC2
Run gunicorn behind nginx on an EC2 instance. nginx serves the frontend files and forwards `/api` and `/health` to gunicorn, so everything is on one address.

### ECS Fargate
Build Docker image → push to ECR → create ECS cluster and service → attach Application Load Balancer.
Older approach. The current login uses a session cookie, which needs the frontend and API on one address (or HTTPS with extra cookie settings).

### Lambda + API Gateway
Package app with `aws-wsgi` → upload ZIP to Lambda → create HTTP API in API Gateway → set payload format to 1.0.
Older approach. The current login uses a session cookie, which needs the frontend and API on one address (or HTTPS with extra cookie settings).

## Database Design

Three DynamoDB tables:

### Login
| Attribute | Type | Role |
|-----------|------|------|
| `email` | String | Partition key |
| `user_name` | String | Display name |
| `password` | String | bcrypt hash |

### Music
| Attribute | Type | Role |
|-----------|------|------|
| `artist` | String | Partition key |
| `title_album` | String | Sort key (`title#album`) |
| `title` | String | Song title |
| `album` | String | Album name |
| `year` | String | Release year |
| `image_url` | String | S3 artwork URL |

The sort key is `title#album` rather than `title` alone because the dataset contains duplicate song titles across different albums by the same artist (e.g. live versions, re-releases). Using the composite key guarantees uniqueness.

**Indexes:**

| Index | Type | Partition Key | Sort Key | Used for |
|-------|------|--------------|----------|----------|
| Base table | — | `artist` | `title_album` | Query all songs by artist |
| `album_index` | LSI | `artist` | `album` | Query albums by a specific artist |
| `year_index` | GSI | `year` (String) | `artist` | Query all songs from a given year |

The Flask API routes each query to the most efficient index:

- **Artist only** → base table `query` on partition key
- **Artist + album** → `album_index` LSI query
- **Year only** → `year_index` GSI query
- **Year + artist** → `year_index` GSI query with sort key condition
- **Title or any other combination** → scan with filter expression
  
### Subscription
| Attribute | Type | Role |
|-----------|------|------|
| `emailId` | String | Partition key (user email) |
| `title_album` | String | Sort key (`title#album`) |
| `title`, `artist`, `album`, `year`, `image_url` | String | Denormalised for fast reads |

Subscription data is denormalised — all display fields are stored at write time so the subscriptions page requires only one DynamoDB query with no joins.

## Architecture

```
Browser
   │  HTTP, one address
   ▼
┌──────────────────────────────┐
│  nginx                       │  serves frontend/ (HTML)
│    │  /api and /health       │
│    ▼                         │
│  gunicorn → Flask (app.py)   │  EC2 (current); ECS and Lambda were earlier versions
└───────┬──────────────┬───────┘
        │              │
        ▼              ▼
┌──────────────┐ ┌──────────────────┐
│  DynamoDB    │ │  S3 (private)    │
│  Login       │ │  artwork/        │
│  Music       │ │  streamed through│
│  Subscription│ │  /api/image      │
└──────────────┘ └──────────────────┘
```

All deployment targets run the same `app.py`. The session-cookie login works best when the frontend and API share one address, which is how the EC2 setup with nginx works.

## Security Fixes (December 2026)

An earlier version passed the user's email from the browser with every request,
and the API trusted it. Anyone could read, add or delete another user's
subscriptions by changing that email. Fixed by:

- Storing the logged-in user in a signed session cookie; subscription routes
  now take the email from the session, never from the request
- Removing a fallback that accepted plain-text passwords
- Refusing to start without `FLASK_SECRET` (it used to default to a guessable value)
- No longer copying `.env` into the Docker image
- Adding automated tests: 7 of the 11 fail on the old version, all pass now

## Known Limitations

- **HTTP only for now.** Once HTTPS is added, set `COOKIE_SECURE=true`.
- **One server.** No load balancer or second instance yet.
  
## Why Flask Image Proxy?

Artwork is stored in a private S3 bucket. Rather than making the bucket public or using presigned URLs (which expire and cause broken images), the `/api/image` endpoint fetches the object from S3 internally and streams it to the browser. This gives permanent, stable image URLs while keeping the bucket private and avoiding any frontend logic to handle URL expiry.
