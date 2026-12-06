"""Public verified results & testimonials showcase."""
from django.shortcuts import render

from core.models import Testimonial

from .models import PublishedResult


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
