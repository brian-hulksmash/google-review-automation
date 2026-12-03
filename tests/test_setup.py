from settings import setup,load
from werkzeug.security import check_password_hash
def test_setup_creates_private_config_and_rejects_reinitialization(tmp_path):
    import pytest
    path=tmp_path/"private-app-data"
    result=setup(path,"long-synthetic-dashboard-password")
    assert check_password_hash(result.password_hash,"long-synthetic-dashboard-password")
    assert len(result.secret_key)>=48 and result.instance_id
    assert load(path).instance_id==result.instance_id
    with pytest.raises(ValueError,match="Already"):
        setup(path,"another-strong-test-password")
