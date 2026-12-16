from django.urls import path

from core.views import admin_views, auth_views, dashboard_views, map_views, ops_views, staff_views

urlpatterns = [
    # Health & Auth
    path('health/', auth_views.health_check, name='health'),
    path('setup/', auth_views.setup_first_admin, name='setup'),
    path('setup/recovery-key/', auth_views.setup_recovery_key, name='setup_recovery_key'),
    path('login/', auth_views.login_view, name='login'),
    path('forgot-password/', auth_views.forgot_password_view, name='forgot_password'),
    path('lock/', auth_views.lock_screen_view, name='lock'),
    path('lock-now/', auth_views.lock_now_view, name='lock_now'),
    path('logout/', auth_views.logout_view, name='logout'),
    path('change-password/', auth_views.change_password_view, name='change_password'),
    path('account/recovery-key/', auth_views.my_recovery_key_view, name='my_recovery_key'),
    path('account/language/', auth_views.set_language_view, name='set_language'),

    # Dashboard & Overview
    path('', dashboard_views.dashboard_view, name='dashboard'),
    path('overview/', dashboard_views.district_overview_view, name='overview'),

    # District GIS Map & APIs
    path('map/', map_views.map_view, name='map'),
    path('api/map/state/', map_views.api_map_state, name='api_map_state'),
    path('api/map/roads/', map_views.api_map_roads, name='api_map_roads'),
    path('api/map/base/', map_views.api_map_base, name='api_map_base'),
    path('api/map/route/', map_views.api_map_route, name='api_map_route'),
    path('api/map/nearest/', map_views.api_map_nearest, name='api_map_nearest'),
    path('api/map/boundaries/preview/', map_views.api_boundaries_preview, name='api_boundaries_preview'),
    path('api/map/boundaries/save/', map_views.api_boundaries_save, name='api_boundaries_save'),
    path('api/map/boundaries/delete/', map_views.api_boundaries_delete, name='api_boundaries_delete'),

    # Sanctioned Strength
    path('sanctioned/', staff_views.sanctioned_view, name='sanctioned'),
    path('sanctioned/save/', staff_views.sanctioned_save_view, name='sanctioned_save'),
    path('sanctioned/template/', staff_views.sanctioned_template_download, name='sanctioned_template'),
    path('sanctioned/import/', staff_views.sanctioned_import_view, name='sanctioned_import'),

    # Staff Management & Find & Units
    path('staff/', staff_views.staff_list_view, name='staff_list'),
    path('api/staff/save/', staff_views.api_staff_save, name='api_staff_save'),
    path('api/staff/<int:sid>/', staff_views.api_staff_detail, name='api_staff_detail'),
    path('api/staff/<int:sid>/transfer/', staff_views.api_staff_transfer, name='api_staff_transfer'),
    path('api/staff/<int:sid>/delete/', staff_views.api_staff_delete, name='api_staff_delete'),
    path('staff/export/csv/', staff_views.export_staff_csv_view, name='export_staff_csv'),
    path('staff/export/excel/', staff_views.export_excel_view, name='export_excel'),
    path('staff/import/template/', staff_views.staff_csv_template_view, name='staff_csv_template'),
    path('staff/import/csv/', staff_views.staff_csv_import_view, name='staff_csv_import'),
    path('find/', staff_views.find_staff_view, name='find_staff'),
    path('units/', staff_views.unit_details_view, name='unit_details'),

    # Resources & Duty Roster & Reports
    path('resources/', ops_views.resources_view, name='resources'),
    path('resources/save/', ops_views.resources_save_view, name='resources_save'),
    path('resources/items/', ops_views.item_types_manage_view, name='item_types_manage'),
    path('roster/', ops_views.roster_view, name='roster'),
    path('api/roster/save/', ops_views.api_duty_save, name='api_duty_save'),
    path('api/roster/<int:duty_id>/delete/', ops_views.api_duty_delete, name='api_duty_delete'),
    path('roster/copy-prev/', ops_views.roster_copy_prev_view, name='roster_copy_prev'),
    path('roster/types/', ops_views.duty_types_manage_view, name='duty_types_manage'),
    path('reports/', ops_views.reports_view, name='reports'),
    path('reports/generate/', ops_views.generate_report_view, name='generate_report'),

    # Administration: Users, Audit, Settings, Backups
    path('users/', admin_views.users_view, name='users'),
    path('audit/', admin_views.audit_view, name='audit'),
    path('settings/', admin_views.settings_view, name='settings'),
    path('backups/now/', admin_views.backup_now_view, name='backup_now'),
    path('backups/download/', admin_views.backup_download_view, name='backup_download'),
    path('backups/restore/', admin_views.restore_backup_view, name='backup_restore'),
]
