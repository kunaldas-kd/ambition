from django.contrib import admin

from .models import Answer, MockTest, Question, TestAttempt


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 1


@admin.register(MockTest)
class MockTestAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "duration_minutes", "total_marks", "negative_marking_enabled", "is_published")
    list_filter = ("is_published", "negative_marking_enabled", "course", "category")
    prepopulated_fields = {"slug": ("title",)}
    inlines = [QuestionInline]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.recalculate_total_marks()


@admin.register(TestAttempt)
class TestAttemptAdmin(admin.ModelAdmin):
    list_display = ("student", "mock_test", "status", "obtained_marks", "accuracy_percent", "is_passed", "started_at")
    list_filter = ("status", "is_passed", "mock_test")


@admin.register(Answer)
class AnswerAdmin(admin.ModelAdmin):
    list_display = ("attempt", "question", "selected_option", "is_correct", "marks_awarded")
