# MoneyTalks AI

MoneyTalks AI is a desktop personal finance management application with an AI-powered assistant. It helps users track expenses, manage budgets, organize savings, and make informed financial decisions.

## Project contents

- Python application source code
- User interface assets and icons
- English and Russian language resources
- Currency conversion service
- AI assistant integration
- Example environment configuration

## Requirements

Install the Python packages listed in `requirements.txt`:

```bash
python -m pip install -r requirements.txt
```

## Configuration

1. Copy `.env.example` to a new file named `.env`.
2. Add your own API credentials and SMTP settings to `.env`.
3. Do not upload `.env` or share its contents.

The `.env.example` file is a template and does not contain real credentials.

## Run

From the project folder, run:

```bash
python main.py
```

## Local data and privacy

Local account and finance databases are created by the application in the `data/` folder. These local database files are intentionally excluded from this repository because they may contain account details, password hashes, conversations, or financial records.

The application can create its local database files when it runs.
