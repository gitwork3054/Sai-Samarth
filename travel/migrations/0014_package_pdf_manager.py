from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("travel", "0013_savedinternationaltrip"),
    ]

    operations = [
        migrations.AddField(
            model_name="package",
            name="pdf_cover_image",
            field=models.ImageField(
                blank=True,
                help_text="Optional dedicated itinerary PDF cover photo. Does not change the website card image.",
                upload_to="pdf-covers/",
            ),
        ),
        migrations.AddField(
            model_name="package",
            name="custom_itinerary_pdf",
            field=models.FileField(
                blank=True,
                help_text="Optional custom PDF. When uploaded, visitors download this instead of the automatically generated itinerary.",
                upload_to="itinerary-pdfs/",
            ),
        ),
        migrations.AddField(
            model_name="hotel",
            name="include_in_pdf",
            field=models.BooleanField(
                default=True,
                help_text="Display this hotel in the automatically generated itinerary PDF.",
            ),
        ),
    ]
