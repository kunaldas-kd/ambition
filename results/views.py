"""Public verified results, testimonials, and Alumni placement showcase."""
from django.db.models import Count, Q
from django.shortcuts import render

from core.models import Testimonial
from core.validators import parse_int_id

from .models import Alumni, PublishedResult


def public_results_view(request):
    results = PublishedResult.objects.filter(
        is_published=True,
        is_verified=True,
        consent_obtained=True,
    ).select_related("course")
    testimonials = Testimonial.objects.filter(
        is_published=True,
        is_verified=True,
        consent_obtained=True,
    )
    return render(
        request,
        "public/results.html",
        {
            "results": results,
            "testimonials": testimonials,
        },
    )


def public_alumni_view(request):
    """Public promotional Alumni & Placed Students showcase (never exposes private phone/email)."""
    q = (request.GET.get("q") or "").strip()
    cat_filter = (request.GET.get("category") or "").strip()
    year_filter = parse_int_id(request.GET.get("year"))

    base_qs = Alumni.objects.filter(
        is_published=True,
        is_verified=True,
        consent_obtained=True,
    ).select_related("course")

    alumni_qs = base_qs
    if q:
        alumni_qs = alumni_qs.filter(
            Q(student_name__icontains=q)
            | Q(job_title__icontains=q)
            | Q(organization__icontains=q)
            | Q(exam_cleared__icontains=q)
            | Q(job_category__icontains=q)
        )
    if cat_filter:
        alumni_qs = alumni_qs.filter(job_category__iexact=cat_filter)
    if year_filter:
        alumni_qs = alumni_qs.filter(passing_year=year_filter)

    job_breakdown = list(
        base_qs.exclude(job_category="")
        .values("job_category")
        .annotate(count=Count("id"))
        .order_by("-count", "job_category")
    )
    role_breakdown = list(
        base_qs.values("job_title", "organization")
        .annotate(count=Count("id"))
        .order_by("-count", "job_title")[:12]
    )
    categories_list = [row["job_category"] for row in job_breakdown]
    years_list = list(base_qs.values_list("passing_year", flat=True).distinct().order_by("-passing_year"))

    return render(
        request,
        "public/alumni.html",
        {
            "alumni_list": alumni_qs,
            "total_alumni": base_qs.count(),
            "job_breakdown": job_breakdown,
            "role_breakdown": role_breakdown,
            "categories_list": categories_list,
            "years_list": years_list,
            "q": q,
            "selected_category": cat_filter,
            "selected_year": str(year_filter or ""),
        },
    )
