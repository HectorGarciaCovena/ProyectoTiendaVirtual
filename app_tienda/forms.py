from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import Usuario


class RegistroForm(UserCreationForm):
    acepta_politicas = forms.BooleanField(
        required=True,
        label="Acepto la Política de Privacidad y los Términos de Uso"
    )

    class Meta:
        model = Usuario
        fields = ['nombre_completo', 'email', 'telefono', 'direccion', 'password1', 'password2']
        widgets = {
            'nombre_completo': forms.TextInput(attrs={'class': 'form-control', 'required': True}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'required': True}),
            'telefono': forms.TextInput(attrs={'class': 'form-control', 'required': True}),
            'direccion': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'required': True}),
            'password1': forms.PasswordInput(attrs={'class': 'form-control', 'required': True}),
            'password2': forms.PasswordInput(attrs={'class': 'form-control', 'required': True}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Refuerzo server-side para que teléfono y dirección sean obligatorios
        self.fields['telefono'].required = True
        self.fields['direccion'].required = True

    def clean_password2(self):
        p1 = self.cleaned_data.get("password1") or ""
        p2 = self.cleaned_data.get("password2") or ""

        if p1 != p2:
            raise forms.ValidationError("Las contraseñas no coinciden.")

        # Misma política que aplicas en el JS
        errores = []
        if len(p1) < 8:
            errores.append("Debe tener al menos 8 caracteres.")
        if not any(c.isupper() for c in p1):
            errores.append("Debe incluir al menos una letra mayúscula.")
        if not any(c.islower() for c in p1):
            errores.append("Debe incluir al menos una letra minúscula.")
        if not any(c.isdigit() for c in p1):
            errores.append("Debe incluir al menos un número.")
        if not any(c in '!@#$%^&*(),.?\":{}|<>' for c in p1):
            errores.append("Debe incluir al menos un símbolo especial.")

        if errores:
            # Muestra todos los requisitos faltantes en el mismo bloque
            raise forms.ValidationError(errores)

        return p2


class PerfilUsuarioForm(forms.ModelForm):
    class Meta:
        model = Usuario
        fields = ['nombre_completo', 'email', 'telefono', 'direccion', 'foto_perfil']
        widgets = {
            'nombre_completo': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'direccion': forms.Textarea(attrs={'class': 'form-control'}),
            'foto_perfil': forms.FileInput(attrs={'class': 'form-control'}),
        }

    def clean_foto_perfil(self):
        imagen = self.cleaned_data.get('foto_perfil')
        if imagen and hasattr(imagen, 'content_type'):
            if not imagen.content_type.startswith('image'):
                raise forms.ValidationError("Solo se permiten archivos de imagen (jpg, png, etc.).")
            if imagen.size > 2 * 1024 * 1024:  # 2MB
                raise forms.ValidationError("La imagen no debe superar los 2MB.")
        return imagen
