"""Job ownership: another user's job must look exactly like a missing one."""

import json
import uuid

from fastapi.testclient import TestClient
from requests import Response

from openeo_fastapi.api.types import Status
from openeo_fastapi.client.jobs import Job
from openeo_fastapi.client.psql.engine import get, modify
from tests.utils import patch_request, post_request

AUTH = {"Authorization": "Bearer oidc/egi/not-real"}


def _userinfo(sub):
    resp = Response()
    resp.status_code = 200
    resp._content = json.dumps({"groups": ["/dev-staff"], "sub": sub}).encode()
    return resp


def _create_job(test_app, job_post, app_settings):
    job_post["process"]["id"] = uuid.uuid4().hex[:16].upper()
    resp = post_request(test_app, f"{app_settings.OPENEO_PREFIX}/jobs", job_post)
    return resp.headers["openeo-identifier"]


def test_get_job_of_other_user_is_404(
    mocked_oidc_config,
    mocked_oidc_userinfo,
    mocked_get_oidc_jwks,
    mocked_validate_token,
    job_post,
    core_api,
    app_settings,
):
    test_app = TestClient(core_api.app)
    job_id = _create_job(test_app, job_post, app_settings)

    mocked_oidc_userinfo.return_value = _userinfo("intruder@testing.test")
    resp = test_app.get(f"{app_settings.OPENEO_PREFIX}/jobs/{job_id}", headers=AUTH)
    assert resp.status_code == 404
    assert "process" not in resp.text


def test_update_job_of_other_user_is_404_and_unchanged(
    mocked_oidc_config,
    mocked_oidc_userinfo,
    mocked_get_oidc_jwks,
    mocked_validate_token,
    job_post,
    core_api,
    app_settings,
):
    test_app = TestClient(core_api.app)
    job_id = _create_job(test_app, job_post, app_settings)
    original_pg_id = job_post["process"]["id"]

    mocked_oidc_userinfo.return_value = _userinfo("intruder@testing.test")
    resp = patch_request(
        test_app,
        f"{app_settings.OPENEO_PREFIX}/jobs/{job_id}",
        {"process": {"id": "PWNED", "process_graph": {"func": "evil"}}},
    )
    assert resp.status_code == 404

    stored = get(get_model=Job, primary_key=uuid.UUID(job_id))
    assert stored.process.id == original_pg_id


def test_missing_job_is_404(
    mocked_oidc_config,
    mocked_oidc_userinfo,
    mocked_get_oidc_jwks,
    mocked_validate_token,
    core_api,
    app_settings,
):
    test_app = TestClient(core_api.app)
    resp = test_app.get(
        f"{app_settings.OPENEO_PREFIX}/jobs/{uuid.uuid4()}", headers=AUTH
    )
    assert resp.status_code == 404


def test_update_running_job_is_locked(
    mocked_oidc_config,
    mocked_oidc_userinfo,
    mocked_get_oidc_jwks,
    mocked_validate_token,
    job_post,
    core_api,
    app_settings,
):
    test_app = TestClient(core_api.app)
    job_id = _create_job(test_app, job_post, app_settings)
    job = get(get_model=Job, primary_key=uuid.UUID(job_id))
    job.status = Status.running
    modify(modify_object=job)

    resp = patch_request(
        test_app,
        f"{app_settings.OPENEO_PREFIX}/jobs/{job_id}",
        {"process": {"id": "NEW", "process_graph": {"func": "x"}}},
    )
    assert resp.status_code == 400
