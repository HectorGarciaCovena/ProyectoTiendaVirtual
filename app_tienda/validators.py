from django.core.exceptions import ValidationError
import re

class ValidarPasswordFuerte:
    def validate(self, password, user=None):
        errores = []

        if len(password) < 8:
            errores.append("Debe tener al menos 10 caracteres.")
        if not re.search(r'[A-Z]', password):
            errores.append("Debe incluir al menos una letra mayúscula.")
        if not re.search(r'[a-z]', password):
            errores.append("Debe incluir al menos una letra minúscula.")
        if not re.search(r'\d', password):
            errores.append("Debe incluir al menos un número.")
        if not re.search(r'[!@#$%^&*(),.?\":{}|<>]', password):
            errores.append("Debe incluir al menos un símbolo especial.")

        if errores:
            raise ValidationError(errores)

    def get_help_text(self):
        return "La contraseña debe tener al menos 10 caracteres, incluyendo mayúsculas, minúsculas, números y símbolos."

