"""Reusable view mixins for owner-scoped resources."""


class OwnedQuerysetMixin:
    """Restrict a view's queryset to the authenticated user's rows.

    Rows of other users are simply not in the queryset, so they answer 404
    ``not_found`` and their existence is never revealed.
    """

    owner_field = "user"

    def get_queryset(self):
        queryset = super().get_queryset()
        return queryset.filter(**{self.owner_field: self.request.user})


class ListWithExtraMixin:
    """Paginated list that adds an aggregate block over the *whole* filter.

    ``build_extra(queryset_or_list)`` receives the full filtered collection (not
    just the current page) and its result is attached under ``extra_key``.
    """

    extra_key = "summary"

    def build_extra(self, collection):
        raise NotImplementedError

    def get_collection(self):
        return self.filter_queryset(self.get_queryset())

    def list(self, request, *args, **kwargs):
        from rest_framework.response import Response

        collection = self.get_collection()
        extra = self.build_extra(collection)
        page = self.paginate_queryset(collection)
        if page is not None:
            response = self.get_paginated_response(
                self.get_serializer(page, many=True).data
            )
        else:
            response = Response(
                {"results": self.get_serializer(collection, many=True).data}
            )
        response.data[self.extra_key] = extra
        return response
