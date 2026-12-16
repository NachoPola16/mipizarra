from django.urls import path
from . import views, cuentas, fichas_admin

urlpatterns = [
    path('', views.index, name='index'),
    path('generar/', views.generar, name='generar'),
    path('reprompt/', views.reprompt_ejercicio, name='reprompt'),
    path('reglamento/', views.reglamento, name='reglamento'),
    path('pdf/', views.descargar_pdf, name='pdf'),
    path('feedback/', views.guardar_feedback, name='feedback'),
    path('jugadas/', cuentas.jugadas, name='jugadas'),
    path('ejercicios/nuevo/', cuentas.ejercicio, name='ejercicio'),
    path('fichas/', fichas_admin.pagina, name='fichas'),
    path('fichas/datos/', fichas_admin.datos, name='fichas_datos'),
    path('fichas/diagrama/vista/', fichas_admin.vista, name='fichas_vista'),
    path('fichas/reemplazar/', fichas_admin.reemplazar, name='fichas_reemplazar'),
    path('fichas/<str:ficha_id>/avisos/', fichas_admin.avisos, name='ficha_avisos'),
    path('fichas/<str:ficha_id>/', fichas_admin.guardar, name='ficha_guardar'),
    path('jugadas/guardadas/', cuentas.guardadas, name='jugadas_guardadas'),
    path('jugadas/guardadas/<int:pk>/', cuentas.guardada, name='jugada_guardada'),
    path('jugadas/biblioteca.json', cuentas.biblioteca_json, name='biblioteca_json'),
    path('jugadas/biblioteca/<str:jid>/', cuentas.biblioteca_guardar, name='biblioteca_guardar'),
    path('cuenta/entrar/', cuentas.Entrar.as_view(), name='entrar'),
    path('cuenta/salir/', cuentas.salir, name='salir'),
    path('sw.js', views.service_worker, name='service_worker'),
    path('privacidad/', views.privacidad, name='privacidad'),
    path('aviso-legal/', views.aviso_legal, name='aviso_legal'),
]
