"""Custom User model and role-based permission helpers for AMBITION."""
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    """Custom manager using email as primary login identifier alongside username."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email)
        username = extra_fields.pop("username", None) or email.split("@")[0]
        base_username = username
        counter = 1
        while self.model.objects.filter(username=username).exists():
            username = f"{base_username}{counter}"
            counter += 1
        user = self.model(email=email, username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault("role", User.Role.STUDENT)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.SUPER_ADMIN)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """Custom User supporting 6 distinct institute roles."""

    class Role(models.TextChoices):
        SUPER_ADMIN = "super_admin", "Super Admin / Owner"
        ADMIN = "admin", "Administrator"
        CONTENT_MANAGER = "content_manager", "Content Manager"
        FACULTY = "faculty", "Teacher / Faculty"
        MARKETING_MANAGER = "marketing_manager", "Marketing Manager"
        STUDENT = "student", "Student"

    email = models.EmailField("email address", unique=True)
    full_name = models.CharField(max_length=150, blank=True)
    mobile_number = models.CharField(max_length=15, blank=True, db_index=True)
    role = models.CharField(
        max_length=32,
        choices=Role.choices,
        default=Role.STUDENT,
        db_index=True,
    )
    institution = models.ForeignKey(
        "core.Institution",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )
    is_account_verified = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    objects = UserManager()

    class Meta:
        ordering = ["-date_joined"]
        indexes = [
            models.Index(fields=["role", "is_active"]),
        ]

    def save(self, *args, **kwargs):
        if not self.username and self.email:
            base_username = self.email.split("@")[0] or "user"
            username = base_username
            counter = 1
            while User.objects.filter(username=username).exclude(pk=self.pk).exists():
                username = f"{base_username}{counter}"
                counter += 1
            self.username = username
        if self.is_superuser:
            self.role = self.Role.SUPER_ADMIN
        if self.role in {self.Role.SUPER_ADMIN, self.Role.ADMIN}:
            self.is_staff = True
        else:
            self.is_staff = False
        super().save(*args, **kwargs)

    @property
    def display_name(self) -> str:
        return self.full_name.strip() or self.get_full_name().strip() or self.email

    @property
    def is_super_admin(self) -> bool:
        return self.is_superuser or self.role == self.Role.SUPER_ADMIN

    @property
    def is_admin_staff(self) -> bool:
        return self.role in {self.Role.SUPER_ADMIN, self.Role.ADMIN} or self.is_superuser

    @property
    def is_content_manager(self) -> bool:
        return self.role == self.Role.CONTENT_MANAGER

    @property
    def is_faculty_member(self) -> bool:
        return self.role == self.Role.FACULTY

    @property
    def is_marketing_manager(self) -> bool:
        return self.role == self.Role.MARKETING_MANAGER

    @property
    def is_student_user(self) -> bool:
        return self.role == self.Role.STUDENT

    @property
    def can_access_admin_dashboard(self) -> bool:
        return self.is_superuser or self.role in {
            self.Role.SUPER_ADMIN,
            self.Role.ADMIN,
            self.Role.CONTENT_MANAGER,
            self.Role.MARKETING_MANAGER,
        }

    def __str__(self) -> str:
        return f"{self.display_name} ({self.get_role_display()})"
