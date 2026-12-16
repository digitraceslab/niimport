"""Signal handlers for the donations app.

Removing a donation's stored data whenever its row is deleted, however the
deletion happens: a single delete, a queryset delete, or a cascade from
deleting the researcher token that owns it.
"""
import logging
import shutil

from django.db.models.signals import post_delete
from django.dispatch import receiver

from donations.models import Donation
from donations.models.archive_donation import donation_dir

logger = logging.getLogger(__name__)


@receiver(post_delete, sender=Donation)
def remove_donation_files(sender, instance, **kwargs):
    """Delete the data directory of a donation that has just been deleted.

    Fires for every donation type: deleting a subclass row deletes its
    ``Donation`` parent row too. A failure is logged and does not stop the
    deletion, so the caller's request still completes.
    """
    directory = donation_dir(instance.pk)
    try:
        shutil.rmtree(directory)
    except FileNotFoundError:
        pass
    except OSError:
        logger.exception(
            "Donation %s deleted, but its data directory %s could not be removed",
            instance.pk, directory,
        )
