from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("travel", "0015_live_pdf_default")]

    operations = [
        migrations.CreateModel(
            name="PackagePdfPhoto",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("image", models.ImageField(upload_to="pdf-reviewed-photos/")),
                ("depicted_place", models.CharField(max_length=120, help_text="Exact attraction or city on the package route; never just a broad region.")),
                ("photo_credit", models.CharField(max_length=250, help_text="Photographer and source / permission or license reference.")),
                ("approved", models.BooleanField(default=False, help_text="Only tick after opening and checking the actual picture: scenic, clear, correct place, no visible people, watermark or text.")),
                ("order", models.PositiveSmallIntegerField(default=0)),
                ("package", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="pdf_photos", to="travel.package")),
            ],
            options={"verbose_name": "Reviewed itinerary PDF photo", "ordering": ["order", "id"]},
        ),
    ]
