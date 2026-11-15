# Python 3.14 compatibility patch for Django 4.2 context copying
try:
    import copy
    import django.template.context as d_ctx

    def _patched_base_copy(self):
        duplicate = self.__class__.__new__(self.__class__)
        duplicate.__dict__.update(self.__dict__)
        return duplicate

    def _patched_context_copy(self):
        duplicate = self.__class__.__new__(self.__class__)
        duplicate.__dict__.update(self.__dict__)
        duplicate.dicts = self.dicts[:]
        return duplicate

    d_ctx.BaseContext.__copy__ = _patched_base_copy
    d_ctx.Context.__copy__ = _patched_context_copy
except Exception:
    pass
