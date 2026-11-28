import pytest

from app.config import Settings, describe_database_url
from app.db import make_engine


@pytest.mark.parametrize("raw", [
    ' DATABASE_URL_UNPOOLED="postgresql://u:p@ep-x.aws.neon.tech/neondb?sslmode=require"\n',
    "psql 'postgresql://u:p@ep-x.aws.neon.tech/neondb?sslmode=require&channel_binding=require'",
    "postgres://u:p@ep-x.aws.neon.tech/neondb?sslmode=require",
])
def test_database_url_cleaned_from_copy_paste(raw):
    url = Settings(_env_file=None, database_url=raw).async_database_url
    assert url == "postgresql+asyncpg://u:p@ep-x.aws.neon.tech/neondb?ssl=require"


def test_bad_database_url_error_hides_password():
    with pytest.raises(RuntimeError) as e:
        make_engine("not a url secretpass")
    assert "secretpass" not in str(e.value) and "DATABASE_URL" in str(e.value)
    assert "p@ss" not in describe_database_url("postgresql://u:p@ss@h/db")
