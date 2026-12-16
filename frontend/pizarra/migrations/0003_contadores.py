from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("pizarra", "0002_jugadabiblioteca")]
    operations = [
        migrations.RunSQL(
            "CREATE TABLE pizarra_contadores (clave TEXT PRIMARY KEY, usados INTEGER NOT NULL, vence INTEGER NOT NULL)",
            "DROP TABLE pizarra_contadores",
        ),
        migrations.RunSQL("CREATE INDEX pizarra_vence ON pizarra_contadores(vence)", "DROP INDEX pizarra_vence"),
    ]
