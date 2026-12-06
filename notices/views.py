"""Public Exam Updates and Current Affairs views."""
import os

from django.contrib import messages
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render

from courses.models import Category

from .models import CurrentAffairsArticle, Notice


def exam_updates_view(request):
    status_filter = (request.GET.get("status") or "").strip()
    category_slug = (request.GET.get("category") or "").strip()
    keyword = (request.GET.get("q") or "").strip()

    notices = Notice.objects.select_related("category").filter(is_published=True)
    if status_filter:
        notices = notices.filter(status=status_filter)
    else:
        notices = notices.exclude(status=Notice.Status.ARCHIVED)
    if category_slug:
        notices = notices.filter(category__slug=category_slug)
    if keyword:
        notices = notices.filter(
            Q(title__icontains=keyword) | Q(exam_name__icontains=keyword) | Q(issuing_authority__icontains=keyword)
        )

    return render(
        request,
        "public/exam_updates.html",
        {
            "notices": notices,
            "categories": Category.objects.filter(is_active=True),
            "selected_status": status_filter,
            "selected_category": category_slug,
            "keyword": keyword,
        },
    )


def current_affairs_list_view(request):
    update_type = (request.GET.get("type") or "").strip()
    keyword = (request.GET.get("q") or "").strip()

    articles = CurrentAffairsArticle.objects.filter(is_published=True)
    if update_type:
        articles = articles.filter(update_type=update_type)
    if keyword:
        articles = articles.filter(
            Q(title__icontains=keyword) | Q(summary__icontains=keyword) | Q(subject_category__icontains=keyword)
        )

    return render(
        request,
        "public/current_affairs.html",
        {
            "articles": articles,
            "selected_type": update_type,
            "keyword": keyword,
            "update_types": CurrentAffairsArticle.UpdateType.choices,
        },
    )


def current_affairs_detail_view(request, slug):
    article = get_object_or_404(CurrentAffairsArticle, slug=slug, is_published=True)
    return render(request, "public/current_affairs_detail.html", {"article": article})


def current_affairs_pdf_view(request, slug):
    article = get_object_or_404(CurrentAffairsArticle, slug=slug, is_published=True)
    if not article.pdf_resource or not os.path.exists(article.pdf_resource.path):
        messages.error(request, "PDF resource is unavailable for this article.")
        return redirect("notices:current_affairs_detail", slug=slug)
    return FileResponse(
        open(article.pdf_resource.path, "rb"),
        as_attachment=True,
        filename=os.path.basename(article.pdf_resource.name),
    )
