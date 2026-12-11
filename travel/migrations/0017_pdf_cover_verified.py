from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("travel", "0016_packagepdfphoto")]

    operations = [
        migrations.AddField(
            model_name="package",
            name="pdf_cover_verified",
            field=models.BooleanField(
                default=False,
                help_text="Approve only after opening the exact cover photo: accurate tour place, attractive real scenery, absolutely no visible people or watermarks.",
            ),
        ),
    ]
