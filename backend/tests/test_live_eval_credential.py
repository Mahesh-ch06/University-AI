"""Test only the workflow input adapter. Runtime validation remains strict."""
import runpy
from pathlib import Path

import pytest


def test_eval_binds_only_the_primary_credential():
    adapter = Path(__file__).resolve().parents[2] / "evals" / "prepare_live_key.py"
    read = runpy.run_path(str(adapter))["evaluation_key"]
    assert read(" test-key\n") == "test-key"
    assert read("test-key,unused-key") == "test-key"
    for value in ("", ",unused-key", "invalid value", "test-key\nINJECT=bad"):
        with pytest.raises(ValueError) as error:
            read(value)
        assert "test-key" not in str(error.value)
