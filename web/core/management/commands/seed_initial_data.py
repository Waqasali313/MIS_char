from django.core.management.base import BaseCommand
from core.services.db_service import StaffService


class Command(BaseCommand):
    help = 'Seed initial Charsadda Police stations, posts, DPO office, designations, items, and duty types.'

    def handle(self, *args, **options):
        StaffService.ensure_seeded()
        self.stdout.write(self.style.SUCCESS('Initial district data seeded/verified successfully.'))
