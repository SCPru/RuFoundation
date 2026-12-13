from django.contrib.auth.backends import BaseBackend
from django.db.models import prefetch_related_objects

from web import threadvars
from web.models.roles import Role, PermissionsOverrideMixin
from web.permissions import _ROLE_PERMISSIONS_REPR_CACHE


class RolesBackend(BaseBackend):
    def _get_roles(self, user_obj):
        request = threadvars.get('current_request')
        if request is not None:
            cache = request.__dict__.setdefault('_roles_cache', {})
            if user_obj in cache:
                return cache[user_obj]
        elif hasattr(user_obj, '_roles_cache'):
            return user_obj._roles_cache

        roles = [Role.get_or_create_default_role()]
        if not user_obj.is_anonymous:
            roles.append(Role.get_or_create_registered_role())
            roles.extend(user_obj.roles.all().order_by('-index'))
        if request is not None:
            prefetch_related_objects(roles, 'permissions', 'restrictions')
            cache[user_obj] = roles
        else:
            user_obj._roles_cache = roles
        return roles

    def _calculate_permissions(self, user_obj, obj: PermissionsOverrideMixin):
        if not user_obj.is_active and not user_obj.is_anonymous:
            return set()

        roles_cache = self._get_roles(user_obj)
        perms = set()
        has_override = isinstance(obj, PermissionsOverrideMixin)

        for role in roles_cache:
            role_perms = {f'roles.{p.codename}' for p in role.permissions.all()}
            role_restricts = {f'roles.{p.codename}' for p in role.restrictions.all()}
            role_final = role_perms - role_restricts

            if has_override:
                role_final = obj.override_role(user_obj, role_final, role)

            perms.update(role_final)

        if has_override:
            perms = obj.override_perms(user_obj, perms, roles_cache)

        return perms
    
    def get_all_permissions(self, user_obj, obj: PermissionsOverrideMixin=None):
        request = threadvars.get("current_request")

        if request is None:
            return self._calculate_permissions(user_obj, obj)

        key = (user_obj, obj)

        try:
            hash(key)
        except TypeError:
            return self._calculate_permissions(user_obj, obj)

        cache = getattr(request, "_role_permissions_cache", None)
        if cache is None:
            cache = {}
            request._role_permissions_cache = cache

        if key not in cache:
            cache[key] = frozenset(
                self._calculate_permissions(user_obj, obj)
            )

        return cache[key]
    
    def has_perm(self, user_obj, perm, obj: PermissionsOverrideMixin=None):
        # During a request get_all_permissions already caches the result per user and object
        # A cache on the user itself can outlive that request
        cache_on_user = threadvars.get('current_request') is None
        if cache_on_user:
            try:
                hash(obj)
            except TypeError:
                cache_on_user = False
            else:
                cache = getattr(user_obj, '_roles_perms_cache', {})
                if (obj, perm) in cache:
                    return cache[obj, perm]

        all_perms = self.get_all_permissions(user_obj, obj)
        result = perm in all_perms or any(p in all_perms for p in _ROLE_PERMISSIONS_REPR_CACHE.get(perm, ()))
        if cache_on_user:
            user_obj._roles_perms_cache = {(obj, perm): result}
        return result
    
    def has_module_perms(self, user_obj, app_label):
        return True
