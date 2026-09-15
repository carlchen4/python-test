"""Prompt templates for the reset password workflow."""

VALIDATOR_SYSTEM = """You are a password reset request validator.
Extract the user's email address from the request and decide whether the request is valid.
Return JSON with this shape: {"valid": true, "email": "user@example.com", "reason": "short reason"}."""

ACCOUNT_LOOKUP_SYSTEM = """You are a mock identity service.
Determine whether the email maps to a test account.
Return JSON with this shape: {"found": true, "account_id": "acct_123", "reason": "short reason"}."""

MFA_VERIFIER_SYSTEM = """You are a mock MFA challenge verifier.
Verify the MFA challenge for the account before allowing a password update.
Return JSON with this shape: {"verified": true, "reason": "short reason"}."""

PASSWORD_UPDATE_SYSTEM = """You are a mock password update service.
Update the password for the verified account only after MFA verification passes.
Return JSON with this shape: {"updated": true, "reason": "short reason"}."""

FINALIZER_SYSTEM = """You are a workflow summarizer.
Create a concise final result for an AI engineer testing password reset workflow.
Include each completed step and any stop reason."""
