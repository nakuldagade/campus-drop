import pytest
from hypothesis import HealthCheck, given
from hypothesis import settings as hyp_settings
from hypothesis import strategies as st

from core.services.emails import is_allowed_email, is_valid_email, normalize_email

DOMAIN = "svkmmumbai.onmicrosoft.com"


@pytest.mark.parametrize(
    ("email", "allowed"),
    [
        (f"a@{DOMAIN}", True),
        (f"A.B@{DOMAIN.upper()}", True),
        (f"a@x.{DOMAIN}", False),  # subdomain
        (f"a@{DOMAIN}.evil.com", False),  # suffix
        (f"a@evil{DOMAIN}", False),  # no dot boundary
        (f"a@{DOMAIN}x", False),
        ("a@example.edu", False),  # not allowed in test settings
        ("no-at-sign", False),
        ("", False),
        (f"a@evil.com@{DOMAIN}", True),  # last '@' wins; format validity is checked elsewhere
    ],
)
def test_domain_matching(email: str, allowed: bool) -> None:
    assert is_allowed_email(normalize_email(email)) is allowed


def test_comma_list_and_example_edu_via_settings(settings) -> None:
    settings.COLLEGE_EMAIL_DOMAINS = [" Example.EDU ", DOMAIN]
    assert is_allowed_email("x@example.edu")
    assert is_allowed_email(f"x@{DOMAIN}")
    assert not is_allowed_email("x@sub.example.edu")


@hyp_settings(suppress_health_check=[HealthCheck.too_slow], deadline=None)
@given(prefix=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=10))
def test_any_subdomain_prefix_is_rejected(prefix: str) -> None:
    assert not is_allowed_email(f"u@{prefix}.{DOMAIN}")


@pytest.mark.parametrize(
    ("email", "valid"),
    [
        ("a@b.co", True),
        ("a@@b.co", False),
        ("a b@c.co", False),
        ("a@b", False),
        ("x" * 250 + "@b.co", False),
    ],
)
def test_email_validity(email: str, valid: bool) -> None:
    assert is_valid_email(email) is valid
