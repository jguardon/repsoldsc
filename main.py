import flet as ft 

def main(page: ft.Page):
    page.title = "Hola Mundo en Flet" 
    page.vertical_alignment = ft.MainAxisAlignment.CENTER 
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
 
    page.add(ft.Text("¡Hola, Mundo!", size=30, weight=ft.FontWeight.BOLD))

ft.run(main)
