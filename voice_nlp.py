# -*- coding: utf-8 -*-
"""
Motor de Voz e NLP Local (Port Python de voice-preprocess, fuzzy-match e voice-parser)
Usado pela funcionalidade Push-to-Talk (Tecla G) no ARPego Desktop Unificado.
"""

import re
import unicodedata
from datetime import datetime, timedelta, timezone

TZ_BR = timezone(timedelta(hours=-3))

NUMBER_MAP = {
    'vinte e quatro': 24, 'vinte e três': 23, 'vinte e tres': 23,
    'vinte e dois': 22, 'vinte e um': 21, 'meio-dia': 12, 'meio dia': 12,
    'meia-noite': 0, 'meia noite': 0, 'zero': 0, 'um': 1, 'uma': 1,
    'dois': 2, 'duas': 2, 'três': 3, 'tres': 3, 'quatro': 4, 'cinco': 5,
    'seis': 6, 'sete': 7, 'oito': 8, 'nove': 9, 'dez': 10, 'onze': 11,
    'doze': 12, 'treze': 13, 'catorze': 14, 'quatorze': 14, 'quinze': 15,
    'dezesseis': 16, 'dezesses': 16, 'dezessete': 17, 'dezoito': 18,
    'dezenove': 19, 'vinte': 20, 'meia': 6
}

ALIAS_MAP = {
    'facini': 'facchini',
    'fachini': 'facchini',
    'faquini': 'facchini',
    'danis ko': 'danisco',
    'danis': 'danisco',
    'cal dic': 'caldic',
    'mind ray': 'mindray',
    'uni med': 'unimed',
    'euro farma': 'eurofarma',
    'bo consultoria': 'boa consultoria'
}

STOP_WORDS = {
    'horas', 'hoje', 'ontem', 'amanha', 'amanhã', 'cliente', 'descricao',
    'descrição', 'aponte', 'aponta', 'todos', 'tudo', 'lançar', 'lancar',
    'registrar', 'com', 'para', 'das', 'ate', 'até', 'almoço', 'almoco'
}


def get_now_br():
    return datetime.now(timezone.utc).astimezone(TZ_BR).replace(tzinfo=None)


def strip_accents(text):
    if not text:
        return ''
    return ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn')


def normalize_text(text):
    if not text:
        return ''
    txt = text.lower().strip()
    txt = re.sub(r'\bnovinhas 17\b', '8 as 17', txt)
    txt = re.sub(r'\bnovinhas\b', '9', txt)
    txt = re.sub(r'\bdescri son\b', 'descrição', txt)
    txt = re.sub(r'\bdescriçao\b', 'descrição', txt)
    txt = re.sub(r'\baponta horas\b', 'aponte horas', txt)
    txt = re.sub(r'\baponta\b', 'aponte', txt)

    for word, val in NUMBER_MAP.items():
        txt = re.sub(rf'\b{re.escape(word)}\b', str(val), txt, flags=re.IGNORECASE)
    return txt


def capitalize_first(text):
    if not text:
        return ''
    t = text.strip()
    return (t[0].upper() + t[1:]) if t else ''


def parse_relative_date(text, reference_date=None):
    norm = normalize_text(text)
    now = reference_date or get_now_br()

    if 'anteontem' in norm:
        return (now - timedelta(days=2)).strftime('%Y-%m-%d')
    if 'ontem' in norm:
        return (now - timedelta(days=1)).strftime('%Y-%m-%d')
    if 'amanhã' in norm or 'amanha' in norm:
        return (now + timedelta(days=1)).strftime('%Y-%m-%d')

    m_date = re.search(r'\b(\d{1,2})[\/\-](\d{1,2})(?:[\/\-](\d{2,4}))?\b', norm)
    if m_date:
        day = int(m_date.group(1))
        month = int(m_date.group(2))
        year = int(m_date.group(3)) if m_date.group(3) else now.year
        if year < 100:
            year += 2000
        try:
            return datetime(year, month, day).strftime('%Y-%m-%d')
        except ValueError:
            pass

    m_day = re.search(r'\bdia\s+(\d{1,2})\b', norm)
    if m_day:
        day = int(m_day.group(1))
        try:
            return datetime(now.year, now.month, day).strftime('%Y-%m-%d')
        except ValueError:
            pass

    return now.strftime('%Y-%m-%d')


def levenshtein_distance(a, b):
    len_a, len_b = len(a), len(b)
    matrix = [[0] * (len_a + 1) for _ in range(len_b + 1)]
    for i in range(len_b + 1):
        matrix[i][0] = i
    for j in range(len_a + 1):
        matrix[0][j] = j
    for i in range(1, len_b + 1):
        for j in range(1, len_a + 1):
            cost = 0 if b[i - 1] == a[j - 1] else 1
            matrix[i][j] = min(
                matrix[i - 1][j - 1] + cost,
                matrix[i][j - 1] + 1,
                matrix[i - 1][j] + 1
            )
    return matrix[len_b][len_a]


def similarity_score(s1, s2):
    norm1 = re.sub(r'[^a-z0-9]', '', strip_accents(s1 or '').lower())
    norm2 = re.sub(r'[^a-z0-9]', '', strip_accents(s2 or '').lower())
    if norm1 == norm2:
        return 1.0
    if not norm1 or not norm2:
        return 0.0
    if norm1 in norm2 or norm2 in norm1:
        return 0.85
    max_len = max(len(norm1), len(norm2))
    return 1.0 - (levenshtein_distance(norm1, norm2) / max_len)


def find_best_client_match(input_text, clients_list):
    if not input_text or not clients_list:
        return None
    normalized_text = strip_accents(input_text).lower().strip()

    for key, replacement in ALIAS_MAP.items():
        if key in normalized_text:
            normalized_text = normalized_text.replace(key, replacement)

    # 1. Match direto ou substring
    for client in clients_list:
        name = strip_accents((client.get('Nome') or client.get('name') or '')).lower().strip()
        if name and name in normalized_text:
            return client

    # 2. Match fuzzy por tokens e bigramas
    tokens = [t for t in re.split(r'\s+', normalized_text) if len(t) > 2]
    phrases = list(tokens)
    for i in range(len(tokens) - 1):
        phrases.append(f"{tokens[i]} {tokens[i + 1]}")

    best_client = None
    max_score = 0.0
    for phrase in phrases:
        if phrase in STOP_WORDS:
            continue
        for client in clients_list:
            name = (client.get('Nome') or client.get('name') or '').strip()
            score = similarity_score(phrase, name)
            if score > max_score:
                max_score = score
                best_client = client

    if best_client and max_score >= 0.55:
        return best_client
    return None


def parse_voice_command(raw_text, clients_list=None, reference_date=None):
    if not raw_text:
        return None
    clients_list = clients_list or []
    text = normalize_text(raw_text)
    norm_no_acc = strip_accents(text)

    # 1. DELETE / EXCLUIR
    if any(k in norm_no_acc for k in ('exclua', 'excluir', 'remova', 'remover', 'apague', 'apagar')):
        client_match = find_best_client_match(text, clients_list)
        is_delete_all = any(k in norm_no_acc for k in ('todos apontamentos', 'todos os apontamentos', 'tudo'))
        is_delete_last = 'ultimo' in norm_no_acc
        target_date = None
        if any(k in norm_no_acc for k in ('hoje', 'ontem', 'dia')) or re.search(r'\d{1,2}[\/\-]\d{1,2}', norm_no_acc):
            target_date = parse_relative_date(text, reference_date)
        return {
            'action': 'delete',
            'clientId': client_match['Id'] if client_match else None,
            'clientName': client_match['Nome'] if client_match else None,
            'date': target_date,
            'deleteAll': is_delete_all and not client_match and not target_date,
            'deleteLast': is_delete_last
        }

    # 2. BULK CREATE / PREENCHER MÊS INTEIRO
    if any(k in norm_no_acc for k in ('preencha o mes', 'mes todo', 'cada dia do mes')):
        client_match = find_best_client_match(text, clients_list)
        hora_inicio, hora_fim, horas = '08:00', '17:00', 8.0
        m_time = re.search(r'das?\s+(\d{1,2})(?::(\d{2}))?\s+as?\s+(\d{1,2})(?::(\d{2}))?', norm_no_acc)
        if m_time:
            h_in, min_in = int(m_time.group(1)), int(m_time.group(2) or 0)
            h_fm, min_fm = int(m_time.group(3)), int(m_time.group(4) or 0)
            hora_inicio = f"{h_in:02d}:{min_in:02d}"
            hora_fim = f"{h_fm:02d}:{min_fm:02d}"
            horas = round(((h_fm * 60 + min_fm) - (h_in * 60 + min_in)) / 60.0, 2)
            if 'almoco' in norm_no_acc or 'intervalo' in norm_no_acc:
                horas = max(1.0, horas - 1.0)
        return {
            'action': 'bulk_create',
            'clientId': client_match['Id'] if client_match else None,
            'clientName': client_match['Nome'] if client_match else None,
            'horaInicio': hora_inicio,
            'horaFim': hora_fim,
            'horas': horas,
            'projeto': client_match['Nome'] if client_match else 'Geral',
            'descricao': 'Apontamento mensal automatizado'
        }

    # 3. UPDATE DESCRIPTION
    if any(k in norm_no_acc for k in ('altere', 'alterar', 'atualize', 'atualizar')):
        client_match = find_best_client_match(text, clients_list)
        target_date = parse_relative_date(text, reference_date)
        new_desc = ''
        idx = text.rfind('para ')
        if idx != -1:
            new_desc = text[idx + 5:].strip()
        return {
            'action': 'update',
            'clientId': client_match['Id'] if client_match else None,
            'clientName': client_match['Nome'] if client_match else None,
            'date': target_date,
            'descricao': capitalize_first(new_desc)
        }

    # 4. CREATE (DEFAULT)
    client_match = find_best_client_match(text, clients_list)
    target_date = parse_relative_date(text, reference_date)
    hora_inicio, hora_fim, horas = '08:00', '17:00', 8.0

    m_range = re.search(r'(?:das?|de)\s+(\d{1,2})(?::(\d{2}))?\s+(?:as?|a)\s+(\d{1,2})(?::(\d{2}))?', norm_no_acc)
    if m_range:
        h_in, min_in = int(m_range.group(1)), int(m_range.group(2) or 0)
        h_fm, min_fm = int(m_range.group(3)), int(m_range.group(4) or 0)
        hora_inicio = f"{h_in:02d}:{min_in:02d}"
        hora_fim = f"{h_fm:02d}:{min_fm:02d}"
        horas = round(((h_fm * 60 + min_fm) - (h_in * 60 + min_in)) / 60.0, 2)
        if 'almoco' in norm_no_acc or 'intervalo' in norm_no_acc:
            horas = max(1.0, horas - 1.0)
    else:
        m_hours = re.search(r'(\d{1,2}(?:[.,]\d)?)\s*horas?', norm_no_acc)
        if m_hours:
            horas = float(m_hours.group(1).replace(',', '.'))
            hora_inicio = '08:00'
            end_mins = int(round(8 * 60 + horas * 60))
            hora_fim = f"{(end_mins // 60) % 24:02d}:{end_mins % 60:02d}"

    m_desc = re.search(r'descri[çc][ãa]o|atividade', text, flags=re.IGNORECASE)
    if m_desc:
        sub = raw_text[m_desc.start():]
        words = sub.split()
        descricao = ' '.join(words[1:]) if len(words) > 1 else ''
    else:
        descricao = 'Atendimento prestado ao cliente'

    inferred_cli = None
    if not client_match:
        m_cli = re.search(r'cliente\s+([a-zA-Z0-9\s]+)', raw_text, flags=re.IGNORECASE)
        if m_cli:
            inferred_cli = m_cli.group(1).strip()

    return {
        'action': 'create',
        'clientId': client_match['Id'] if client_match else None,
        'clientName': client_match['Nome'] if client_match else inferred_cli,
        'date': target_date,
        'horaInicio': hora_inicio,
        'horaFim': hora_fim,
        'horas': horas,
        'projeto': client_match['Nome'] if client_match else (inferred_cli or 'Apontamento Geral'),
        'descricao': capitalize_first(descricao)
    }
