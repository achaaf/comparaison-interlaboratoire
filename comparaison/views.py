from decimal import Decimal, InvalidOperation
from io import BytesIO
from textwrap import wrap

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .models import LaboratoryProfile, Measurement, Notification, Participant, PressurePoint, ReferenceInfo


MAX_PARTICIPANTS = 15
DEFAULT_POINTS = [10, 20, 50, 100, 200, 300, 400]


def login_view(request):
    if request.user.is_authenticated:
        return redirect('comparaison:dashboard')

    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = authenticate(
            request,
            username=form.cleaned_data['username'],
            password=form.cleaned_data['password'],
        )
        if user is not None:
            login(request, user)
            return redirect(request.GET.get('next') or reverse('comparaison:dashboard'))

    return render(request, 'comparaison/login.html', {'form': form})


def signup_view(request):
    if request.user.is_authenticated:
        return redirect('comparaison:dashboard')

    form = UserCreationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, 'Compte cree avec succes.')
        return redirect('comparaison:dashboard')

    return render(request, 'comparaison/signup.html', {'form': form})


def logout_view(request):
    logout(request)
    messages.success(request, 'Vous etes deconnecte.')
    return redirect('comparaison:login')


def notify_user(user, title, message, level='info'):
    Notification.objects.create(user=user, title=title, message=message, level=level)


def to_decimal(value, default=None):
    if value in (None, ''):
        return default
    try:
        return Decimal(str(value).replace(',', '.'))
    except (InvalidOperation, ValueError):
        return default


def setup_defaults():
    reference, _ = ReferenceInfo.objects.get_or_create(pk=1)
    if not PressurePoint.objects.exists():
        for index, nominal in enumerate(DEFAULT_POINTS):
            PressurePoint.objects.create(
                nominal=Decimal(nominal),
                reference_value=Decimal(nominal),
                reference_uncertainty=(Decimal(nominal) * Decimal('0.002')).quantize(Decimal('0.001')),
                order=index + 1,
            )
    return reference


def get_measurement_map(participants, points):
    measurements = Measurement.objects.select_related('participant', 'point').filter(
        participant__in=participants,
        point__in=points,
    )
    return {(m.participant_id, m.point_id): m for m in measurements}


def build_context(active_participant_id=None, report_text='', user=None):
    reference = setup_defaults()
    points = list(PressurePoint.objects.all())
    participants = list(Participant.objects.all())
    active_participant = None

    if active_participant_id:
        active_participant = next((p for p in participants if p.id == active_participant_id), None)
    if not active_participant and participants:
        active_participant = participants[0]

    measurement_map = get_measurement_map(participants, points)
    participant_rows = []
    total = 0
    compliant_total = 0

    for participant in participants:
        row = {
            'participant': participant,
            'measurements': [],
            'total': 0,
            'compliant': 0,
            'pct': None,
        }
        for point in points:
            measurement = measurement_map.get((participant.id, point.id))
            result = measurement.result if measurement else None
            if result and result['compliant'] is not None:
                row['total'] += 1
                total += 1
                if result['compliant']:
                    row['compliant'] += 1
                    compliant_total += 1
            row['measurements'].append({
                'point': point,
                'measurement': measurement,
                'result': result,
            })
        if row['total']:
            row['pct'] = round((row['compliant'] / row['total']) * 100)
        participant_rows.append(row)

    global_pct = round((compliant_total / total) * 100) if total else 0
    active_measurements = []
    if active_participant:
        for row in participant_rows:
            if row['participant'].id == active_participant.id:
                active_measurements = row['measurements']
                break

    point_stats = []
    for point in points:
        point_total = 0
        point_compliant = 0
        for participant in participants:
            measurement = measurement_map.get((participant.id, point.id))
            result = measurement.result if measurement else None
            if result and result['compliant'] is not None:
                point_total += 1
                if result['compliant']:
                    point_compliant += 1
        point_stats.append({
            'point': point,
            'total': point_total,
            'compliant': point_compliant,
            'pct': round((point_compliant / point_total) * 100) if point_total else 0,
        })

    notification_qs = Notification.objects.filter(user=user) if user else Notification.objects.none()
    unread_notifications = notification_qs.filter(is_read=False).count()

    return {
        'reference': reference,
        'points': points,
        'participants': participants,
        'participant_rows': participant_rows,
        'active_participant': active_participant,
        'active_measurements': active_measurements,
        'measurement_map': measurement_map,
        'max_participants': MAX_PARTICIPANTS,
        'total': total,
        'compliant_total': compliant_total,
        'global_pct': global_pct,
        'point_stats': point_stats,
        'unread_notifications': unread_notifications,
        'latest_notifications': notification_qs.order_by('-created_at')[:4],
        'report_text': report_text,
    }


def generate_report(context):
    reference = context['reference']
    participants = context['participants']
    points = context['points']
    lines = [
        'RAPPORT DE COMPARAISON INTERLABORATOIRE - MESURE DE PRESSION',
        f'Laboratoire pilote : {reference.labo or "(non renseigne)"}',
        f'Instrument de transfert : {reference.instrument or "(non renseigne)"}',
        f'Grandeur mesuree : pression {"relative" if reference.grandeur == "relative" else "absolue"}',
        f'Nombre de participants : {len(participants)} / {MAX_PARTICIPANTS} attendus',
        '',
        'PALIERS DE PRESSION',
    ]

    for point in points:
        lines.append(
            f'  - {point.nominal:g} bar : valeur de reference {point.reference_value:g} bar, '
            f'incertitude U(k=2) = {point.reference_uncertainty:g} bar'
        )

    lines.extend(['', 'RESULTATS PAR ENTREPRISE'])
    for row in context['participant_rows']:
        if row['pct'] is None:
            verdict = 'aucune donnee'
            pct = 'N/A'
        elif row['pct'] == 100:
            verdict = 'satisfaisant'
            pct = f'{row["pct"]}%'
        elif row['pct'] >= 70:
            verdict = 'a surveiller'
            pct = f'{row["pct"]}%'
        else:
            verdict = 'non satisfaisant'
            pct = f'{row["pct"]}%'
        lines.append(
            f'  - {row["participant"].name} : {row["compliant"]}/{row["total"]} '
            f'points conformes ({pct}) - {verdict}'
        )

    lines.extend([
        '',
        'CONCLUSION GLOBALE',
        f'  Taux de conformite global : {context["global_pct"]}% '
        f'({context["compliant_total"]}/{context["total"]} mesures dans les limites |En| <= 1)',
        "  Methode d'evaluation : ecart normalise (En-score), seuil de satisfaction |En| <= 1.",
    ])
    return '\n'.join(lines)


@login_required
def dashboard(request):
    active_id = request.GET.get('participant')
    active_id = int(active_id) if active_id and active_id.isdigit() else None
    report_text = ''

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'save_reference':
            reference = setup_defaults()
            reference.labo = request.POST.get('labo', '').strip()
            reference.instrument = request.POST.get('instrument', '').strip()
            reference.grandeur = request.POST.get('grandeur', 'relative')
            reference.save()
            messages.success(request, 'Configuration enregistree.')
            return redirect(reverse('comparaison:dashboard') + '#configuration')

        if action == 'save_points':
            for point in PressurePoint.objects.all():
                nominal = to_decimal(request.POST.get(f'nominal_{point.id}'), point.nominal)
                reference_value = to_decimal(request.POST.get(f'reference_value_{point.id}'), point.reference_value)
                uncertainty = to_decimal(request.POST.get(f'reference_uncertainty_{point.id}'), point.reference_uncertainty)
                point.nominal = nominal
                point.reference_value = reference_value
                point.reference_uncertainty = uncertainty
                point.save()
            messages.success(request, 'Paliers mis a jour.')
            return redirect(reverse('comparaison:dashboard') + '#paliers')

        if action == 'add_point':
            last = PressurePoint.objects.order_by('-order', '-nominal').first()
            nominal = (last.nominal * 2) if last else Decimal('10')
            PressurePoint.objects.create(
                nominal=nominal,
                reference_value=nominal,
                reference_uncertainty=(nominal * Decimal('0.002')).quantize(Decimal('0.001')),
                order=(last.order + 1) if last else 1,
            )
            return redirect(reverse('comparaison:dashboard') + '#paliers')

        if action == 'add_participant':
            if Participant.objects.count() >= MAX_PARTICIPANTS:
                messages.error(request, 'Le maximum de 15 participants est deja atteint.')
                return redirect(reverse('comparaison:dashboard') + '#participants')
            participant = Participant.objects.create(
                name=request.POST.get('participant_name', '').strip() or f'Entreprise {Participant.objects.count() + 1}'
            )
            return redirect(reverse('comparaison:participant_detail', args=[participant.id]))

        if action == 'generate_report':
            context = build_context(active_id, user=request.user)
            report_text = generate_report(context)
            notify_user(request.user, 'Rapport genere', 'Le rapport final a ete genere depuis le tableau de bord.', 'success')

    context = build_context(active_id, report_text, request.user)
    return render(request, 'comparaison/dashboard.html', context)


@login_required
def participant_detail(request, participant_id):
    participant = get_object_or_404(Participant, pk=participant_id)

    if request.method == 'POST':
        participant.name = request.POST.get('name', participant.name).strip() or participant.name
        participant.save()

        for point in PressurePoint.objects.all():
            value = to_decimal(request.POST.get(f'value_{point.id}'))
            uncertainty = to_decimal(request.POST.get(f'uncertainty_{point.id}'))
            measurement, _ = Measurement.objects.get_or_create(participant=participant, point=point)
            measurement.value = value
            measurement.uncertainty = uncertainty
            measurement.save()
            result = measurement.result
            if result and result['compliant'] is False:
                notify_user(
                    request.user,
                    'Mesure non conforme',
                    f'{participant.name} depasse la limite |En| <= 1 au palier {point.nominal:g} bar (En = {result["en_score"]}).',
                    'danger',
                )

        messages.success(request, 'Mesures enregistrees.')
        return redirect(reverse('comparaison:participant_detail', args=[participant.id]))

    context = build_context(participant.id, user=request.user)
    return render(request, 'comparaison/dashboard.html', context)


@login_required
def delete_participant(request, participant_id):
    participant = get_object_or_404(Participant, pk=participant_id)
    if request.method == 'POST':
        participant.delete()
        messages.success(request, 'Participant supprime.')
    return redirect(reverse('comparaison:dashboard') + '#participants')


@login_required
def delete_point(request, point_id):
    point = get_object_or_404(PressurePoint, pk=point_id)
    if request.method == 'POST':
        point.delete()
        messages.success(request, 'Palier supprime.')
    return redirect(reverse('comparaison:dashboard') + '#paliers')


@login_required
def profile_view(request):
    profile, _ = LaboratoryProfile.objects.get_or_create(user=request.user)

    if request.method == 'POST':
        profile.laboratory_name = request.POST.get('laboratory_name', '').strip()
        profile.manager_name = request.POST.get('manager_name', '').strip()
        profile.email = request.POST.get('email', '').strip()
        profile.phone = request.POST.get('phone', '').strip()
        profile.address = request.POST.get('address', '').strip()
        profile.accreditation_number = request.POST.get('accreditation_number', '').strip()
        profile.notes = request.POST.get('notes', '').strip()
        profile.save()
        notify_user(request.user, 'Profil mis a jour', 'Les informations du laboratoire ont ete enregistrees.', 'success')
        messages.success(request, 'Profil laboratoire enregistre.')
        return redirect('comparaison:profile')

    return render(request, 'comparaison/profile.html', {'profile': profile})


@login_required
def notifications_view(request):
    if request.method == 'POST':
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        messages.success(request, 'Notifications marquees comme lues.')
        return redirect('comparaison:notifications')

    notifications = Notification.objects.filter(user=request.user)
    return render(request, 'comparaison/notifications.html', {'notifications': notifications})


def pdf_escape(value):
    return str(value).replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def make_simple_pdf(title, text):
    stream_lines = ['BT', '/F1 18 Tf', '50 790 Td', f'({pdf_escape(title)}) Tj', '/F1 10 Tf', '0 -26 Td']
    for raw_line in text.splitlines():
        line = raw_line or ' '
        for part in wrap(line, width=92) or [' ']:
            stream_lines.append(f'({pdf_escape(part)}) Tj')
            stream_lines.append('0 -14 Td')
    stream_lines.append('ET')
    content = '\n'.join(stream_lines).encode('latin-1', errors='replace')

    objects = [
        b'1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n',
        b'2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n',
        b'3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n',
        b'4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n',
        b'5 0 obj << /Length ' + str(len(content)).encode() + b' >> stream\n' + content + b'\nendstream endobj\n',
    ]
    buffer = BytesIO()
    buffer.write(b'%PDF-1.4\n')
    offsets = [0]
    for obj in objects:
        offsets.append(buffer.tell())
        buffer.write(obj)
    xref = buffer.tell()
    buffer.write(f'xref\n0 {len(objects) + 1}\n'.encode())
    buffer.write(b'0000000000 65535 f \n')
    for offset in offsets[1:]:
        buffer.write(f'{offset:010d} 00000 n \n'.encode())
    buffer.write(f'trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode())
    return buffer.getvalue()


@login_required
def export_report_pdf(request):
    context = build_context(user=request.user)
    report_text = generate_report(context)
    profile, _ = LaboratoryProfile.objects.get_or_create(user=request.user)
    if profile.laboratory_name:
        report_text = f'Profil laboratoire : {profile.laboratory_name}\nResponsable : {profile.manager_name or "-"}\n\n{report_text}'
    pdf = make_simple_pdf('Rapport de comparaison interlaboratoire', report_text)
    notify_user(request.user, 'Export PDF', 'Le rapport final a ete exporte en PDF.', 'success')
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="rapport-comparaison-interlaboratoire.pdf"'
    return response

# Create your views here.
