"""D5 (docs/cto-answers-14.md): در صفحه‌ها فقط عنوان نقش نشان داده می‌شود، هرگز نام شخصی یا نام کاربری."""

from django.test import TestCase
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.officialforms.models import FormVersion
from dastyar.passport_renewal import form001, form001_ops as ops

from . import factories as f

SECRET_FIRST, SECRET_LAST = "Parvaneh", "Zarrinkelk"


class RoleTitleTests(TestCase):
    def setUp(self):
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.col = f.colleague(self.office)
        for m in (self.resp, self.col):
            m.user.first_name, m.user.last_name = SECRET_FIRST, SECRET_LAST
            m.user.save()
        self.customer = f.customer(self.office, "RAD", "راد")
        self.case, _ = cases.open_case(self.resp, self.customer, f.passport_service())
        cases.assign_case(self.resp, self.case, self.col)
        self.client.force_login(self.resp.user)

    def assert_no_person(self, response):
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for secret in (SECRET_FIRST, SECRET_LAST, self.resp.user.username, self.col.user.username):
            self.assertNotIn(secret, html)

    def test_case_list_detail_and_form_pages_show_no_personal_names(self):
        self.assert_no_person(self.client.get(reverse("case_list")))
        self.assert_no_person(self.client.get(reverse("case_detail", args=[self.case.pk])))

    def test_saved_versions_show_the_role_title(self):
        FormVersion.objects.create(
            case=self.case, form_code=form001.FORM_CODE, template_label="t", number=1, data={}, saved_by=self.col.user,
        )
        page = self.client.get(reverse("case_detail", args=[self.case.pk]))
        self.assert_no_person(page)
        rows = ops.versions(self.resp, self.case)
        self.assertEqual(rows[0].saved_role, self.col.get_role_display())
