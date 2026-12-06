"""Public website core views (Home, About, Contact, FAQ, Legal pages, Error handlers)."""
from django.shortcuts import render

from courses.models import Category, Course
from faculty.models import FacultyProfile
from materials.models import Material
from notices.models import CurrentAffairsArticle, Notice
from results.models import PublishedResult

from .models import FAQ, Testimonial


def home_view(request):
    categories = Category.objects.filter(is_active=True).order_by("display_order", "name")
    featured_courses = (
        Course.objects.select_related("category")
        .filter(is_published=True, is_active=True)
        .order_by("-is_featured", "title")[:6]
    )
    faculty_members = FacultyProfile.objects.filter(is_published=True, is_verified=True)[:4]
    notices = Notice.objects.filter(is_published=True, status=Notice.Status.ACTIVE).order_by("-notice_date")[:4]
    results = PublishedResult.objects.filter(
        is_published=True, is_verified=True, consent_obtained=True
    )[:4]
    testimonials = Testimonial.objects.filter(
        is_published=True, is_verified=True, consent_obtained=True
    )[:3]
    public_materials = Material.objects.filter(is_active=True, is_public=True)[:4]
    latest_affairs = CurrentAffairsArticle.objects.filter(is_published=True)[:3]

    return render(
        request,
        "public/home.html",
        {
            "categories": categories,
            "featured_courses": featured_courses,
            "faculty_members": faculty_members,
            "notices": notices,
            "results": results,
            "testimonials": testimonials,
            "public_materials": public_materials,
            "latest_affairs": latest_affairs,
        },
    )


def about_view(request):
    categories = Category.objects.filter(is_active=True)
    return render(request, "public/about.html", {"categories": categories})


def contact_view(request):
    return render(request, "public/contact.html")


def faq_view(request):
    faqs = FAQ.objects.filter(is_published=True).order_by("display_order", "id")
    return render(request, "public/faq.html", {"faqs": faqs})


def privacy_policy_view(request):
    return render(request, "public/privacy_policy.html")


def terms_view(request):
    return render(request, "public/terms.html")


def disclaimer_view(request):
    return render(request, "public/disclaimer.html")


def custom_404_view(request, exception=None):
    return render(request, "404.html", status=404)


def custom_403_view(request, exception=None):
    return render(request, "403.html", status=403)
