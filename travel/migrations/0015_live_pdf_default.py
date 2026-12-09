from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("travel", "0014_package_pdf_manager")]

    operations = [
        migrations.AddField(
            model_name="package",
            name="use_custom_pdf",
            field=models.BooleanField(
                default=False,
                help_text="OFF: Always generate this brochure from the latest package, hotel, itinerary and pricing data. ON: serve the uploaded static PDF instead (it will not auto-update).",
            ),
        ),
    ]
