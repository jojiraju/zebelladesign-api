from rest_framework import serializers

from accounts.models import User


def session_user(user: User) -> dict:
    return {"id": str(user.pk), "uid": str(user.pk), "email": user.email, "name": user.name, "role": user.role}


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)


class CustomerSerializer(serializers.ModelSerializer):
    uid = serializers.CharField(source="pk", read_only=True)
    createdAt = serializers.DateTimeField(source="date_joined", read_only=True)
    lastSignIn = serializers.DateTimeField(source="last_login", read_only=True)

    class Meta:
        model = User
        fields = ["uid", "email", "name", "verified", "createdAt", "lastSignIn", "role"]
