from django.shortcuts import redirect, render
from django.contrib import messages
from django.http import HttpResponse
from django.views.decorators.http import require_http_methods

from django_ratelimit.decorators import ratelimit

from donations.models import Donation, Participant


@ratelimit(key="ip", rate="10/m", method="POST", block=True)
@ratelimit(key="ip", rate="60/m", method="GET", block=True)
@require_http_methods(["GET", "POST"])
def home(request):
    """Home page view."""
    if request.method == 'POST':
        token_input = request.POST.get('token_input', '').strip()
        if token_input:
            # Try to find a matching donation or participant token.
            donation = Donation.get_by_raw_token(token_input)
            if donation:
                return redirect('donation-entry', donation_token=token_input)
            participant = Participant.get_by_raw_token(token_input)
            if participant:
                return redirect('participant-entry', token=token_input)
        # If no match found, show an error message.
        messages.error(request, 'Invalid token. Please try again.')
        return render(request, 'home.html')
    else:
        return render(request, 'home.html')


@ratelimit(key="ip", rate="60/m", block=True)
@require_http_methods(["GET"])
def terms_of_service(request):
    """Public terms of service page."""
    return render(request, 'donations/terms_of_service.html')


@ratelimit(key="ip", rate="60/m", block=True)
@require_http_methods(["GET"])
def privacy_notice(request):
    """Public privacy notice page."""
    return render(request, 'donations/privacy_notice.html')


def rate_limited(request, exception=None):
    return HttpResponse("Too many requests. Please try again later.", status=429)
