"""Tests that a donation's data files go when the donation goes.

Covers every way a donation's data directory can be removed: deleting the
donation itself, deleting the researcher that owns it, the participant
revoking it, and the periodic cleanup of donations without a researcher and
of data directories without a donation. Equally, data that still belongs to a
donation must never be touched.
"""
import os
import shutil
import tempfile
from unittest.mock import patch

from django.test import TestCase

from donations.models import Donation, GoogleDonation, ResearcherToken
from donations.models.archive_donation import DATA_ROOT, donation_dir
from donations.tasks import expire_donations


class DataDirectoryTestCase(TestCase):
    """Runs each test in an empty working directory, so ``data/`` is its own."""

    def setUp(self):
        previous = os.getcwd()
        workdir = tempfile.mkdtemp(prefix="data-deletion-")
        os.chdir(workdir)
        self.addCleanup(shutil.rmtree, workdir, ignore_errors=True)
        self.addCleanup(os.chdir, previous)
        self.researcher = ResearcherToken.objects.create(name='r')

    def _donation_with_files(self, researcher=None):
        """A donation with a data file on disk, owned by the test's researcher."""
        donation = GoogleDonation.objects.create(researcher=researcher or self.researcher)
        self._write_file(donation_dir(donation.pk))
        return donation

    def _write_file(self, directory):
        path = os.path.join(directory, 'google_portability', 'youtube_history', 'combined.parquet')
        os.makedirs(os.path.dirname(path))
        with open(path, 'wb') as handle:
            handle.write(b'PARE')
        return path


class DeletingADonationTests(DataDirectoryTestCase):
    """Deleting a donation row removes its data directory, and only that."""

    def test_deleting_a_donation_removes_its_files(self):
        donation = self._donation_with_files()
        directory = donation_dir(donation.pk)
        donation.delete()
        self.assertFalse(os.path.exists(directory))

    def test_deleting_through_the_base_model_removes_the_files(self):
        donation = self._donation_with_files()
        directory = donation_dir(donation.pk)
        Donation.objects.get(pk=donation.pk).delete()
        self.assertFalse(os.path.exists(directory))

    def test_other_donations_keep_their_files(self):
        deleted = self._donation_with_files()
        kept = self._donation_with_files()
        deleted.delete()
        self.assertTrue(os.path.isdir(donation_dir(kept.pk)))

    def test_donation_without_files_deletes_cleanly(self):
        donation = GoogleDonation.objects.create(researcher=self.researcher)
        donation.delete()
        self.assertFalse(Donation.objects.filter(pk=donation.pk).exists())

    def test_deleting_the_researcher_removes_donations_and_files(self):
        """The end of a study: the cascade must not leave data behind."""
        first = self._donation_with_files()
        second = self._donation_with_files()
        other = self._donation_with_files(
            researcher=ResearcherToken.objects.create(name='other'),
        )

        self.researcher.delete()

        for donation in (first, second):
            self.assertFalse(Donation.objects.filter(pk=donation.pk).exists())
            self.assertFalse(os.path.exists(donation_dir(donation.pk)))
        self.assertTrue(Donation.objects.filter(pk=other.pk).exists())
        self.assertTrue(os.path.isdir(donation_dir(other.pk)))


class RevokingADonationTests(DataDirectoryTestCase):
    """A participant revoking a donation removes its files."""

    def _post_revoke(self, donation):
        session = self.client.session
        session['donation_pk'] = donation.pk
        session['donation_token'] = str(donation._raw_token)
        session.save()
        return self.client.post('/donate/revoke/')

    @patch.object(GoogleDonation, 'revoke', return_value=(True, "Revoked."))
    def test_revoking_removes_the_files(self, mock_revoke):
        donation = self._donation_with_files()
        response = self._post_revoke(donation)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Donation.objects.filter(pk=donation.pk).exists())
        self.assertFalse(os.path.exists(donation_dir(donation.pk)))

    @patch.object(GoogleDonation, 'revoke', return_value=(False, "Network error."))
    def test_failed_platform_revocation_still_removes_the_files(self, mock_revoke):
        donation = self._donation_with_files()
        self._post_revoke(donation)
        self.assertFalse(os.path.exists(donation_dir(donation.pk)))


@patch.object(GoogleDonation, 'revoke', return_value=(True, "Revoked."))
class CleanupTests(DataDirectoryTestCase):
    """The periodic cleanup removes what nothing owns, and nothing else."""

    def test_donation_without_researcher_is_deleted_with_its_files(self, mock_revoke):
        donation = GoogleDonation.objects.create()
        self._write_file(donation_dir(donation.pk))
        expire_donations()
        self.assertFalse(Donation.objects.filter(pk=donation.pk).exists())
        self.assertFalse(os.path.exists(donation_dir(donation.pk)))

    def test_directory_without_donation_is_deleted(self, mock_revoke):
        orphan = donation_dir(999999)
        self._write_file(orphan)
        expire_donations()
        self.assertFalse(os.path.exists(orphan))

    def test_directory_of_existing_donation_is_kept(self, mock_revoke):
        donation = self._donation_with_files()
        expire_donations()
        self.assertTrue(Donation.objects.filter(pk=donation.pk).exists())
        self.assertTrue(os.path.isdir(donation_dir(donation.pk)))

    def test_only_the_orphan_is_deleted(self, mock_revoke):
        donation = self._donation_with_files()
        orphan = donation_dir(donation.pk + 1000)
        self._write_file(orphan)
        expire_donations()
        self.assertFalse(os.path.exists(orphan))
        self.assertTrue(os.path.isdir(donation_dir(donation.pk)))

    def test_entries_not_named_by_a_pk_are_kept(self, mock_revoke):
        archives = os.path.join(DATA_ROOT, 'archives')
        self._write_file(archives)
        loose_file = os.path.join(DATA_ROOT, '123')
        with open(loose_file, 'wb') as handle:
            handle.write(b'not a directory')
        expire_donations()
        self.assertTrue(os.path.isdir(archives))
        self.assertTrue(os.path.isfile(loose_file))

    def test_missing_data_root_is_not_an_error(self, mock_revoke):
        self.assertFalse(os.path.exists(DATA_ROOT))
        expire_donations()
