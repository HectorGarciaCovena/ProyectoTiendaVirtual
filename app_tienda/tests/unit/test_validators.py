import re

def test_password_front_rules_example():
    # Si expusiste un regex o tu validador custom en app_tienda.validators,
    # aquí harías import y probarías varias contraseñas.
    # Este es un placeholder conceptual:
    pw = "Abcdef1!"
    assert re.search(r"[A-Z]", pw) and re.search(r"[a-z]", pw) and re.search(r"\d", pw)
