# Contexto del proyecto: App gráfica multiplataforma en Python + Flet 1.2.0
- **Entorno**: Usa siempre `.venv/bin/python` (si existe). Verifica la API real instalada con `python -c "import flet as ft; print(dir(ft))"` antes de asumir nombres de controles. 
- **Sintaxis Flet 1.2.1**: Escribe código estrictamente compatible con Flet >= 1.0 (usa `@ft.component` o herencia directa de controles nativos; nunca uses `ft.UserControl` ni patrones obsoletos de Flet 0.x). 
- **Diseño**: Prioriza layouts adaptables (`expand=True`, `ft.ResponsiveRow`, `ft.SafeArea`) válidos para escritorio y móvil. 
- **Arquitectura**: Separa vistas (`views/`), componentes (`components/`) y lógica (`services/`). Usa tipado estático (`typing`). 
- **Verificación obligatoria**:
  - NUNCA ejecutes `flet run` ni lances interfaces gráficas desde la terminal (bloquea el agente). 
  - Tras cada edición, ejecuta `python -m py_compile <archivo.py>` para validar sintaxis sin abrir ventanas.
