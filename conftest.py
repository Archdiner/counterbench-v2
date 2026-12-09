"""pytest collection config.

test_degrade/adversarial/validate are script-style: their test bodies are
nested inside module-level fixture setup (tempfile contexts) and execute
on import — incompatible with pytest collection. Run them directly:
    python3 tests/test_degrade.py  (etc.)
Everything else in tests/ is proper pytest style.
"""
collect_ignore = ["tests/test_degrade.py", "tests/test_adversarial.py",
                  "tests/test_validate.py"]
