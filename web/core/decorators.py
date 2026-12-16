import functools
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect

from core.services.constants import PERM_TEXT, ROLES


def require_perm(perm, api=False):
    """Enforce role permissions on every protected view and API endpoint."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(request, *args, **kwargs):
            svc = getattr(request, 'app_service', None)
            u = getattr(request, 'app_user', None)
            if not u or not svc:
                if api:
                    return JsonResponse({'error': 'Authentication required.'}, status=401)
                return redirect('/login/')
            if not svc.can(perm):
                role_label = ROLES.get(u['role'], u['role'])
                msg = f'Your account ({role_label}) is not allowed to {PERM_TEXT.get(perm, perm)}.'
                if api:
                    return JsonResponse({'error': msg}, status=403)
                messages.error(request, msg)
                return redirect(request.META.get('HTTP_REFERER') or '/')
            return fn(request, *args, **kwargs)
        return wrapper
    return deco
