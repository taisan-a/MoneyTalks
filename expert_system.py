"""Логика экспертной системы Money Talks AI."""

WEIGHTS = {
    'K1': 0.30,
    'K2': 0.15,
    'K3': 0.20,
    'K4': 0.20,
    'K5': 0.15
}

CRITERIA_NAMES = {
    'K1': 'Эффективность накопления',
    'K2': 'Простота выполнения',
    'K3': 'Финансовая безопасность',
    'K4': 'Скорость достижения цели',
    'K5': 'Гибкость'
}

ALTERNATIVES = {
    'A1': 'Экономия на повседневных расходах',
    'A2': 'Фиксированные накопления',
    'A3': 'Комбинированная стратегия'
}


def validate_scores(scores, expert_count=3):
    if expert_count < 3:
        raise ValueError('Для оценки необходимо минимум три эксперта.')

    for alt_code in ALTERNATIVES:
        if alt_code not in scores:
            raise ValueError('Не заполнены оценки всех альтернатив.')

        for criterion_code in WEIGHTS:
            values = scores[alt_code].get(criterion_code, [])
            if len(values) != expert_count:
                raise ValueError('Для каждого критерия нужны оценки всех трёх экспертов.')

            for value in values:
                if not isinstance(value, (int, float)) or value < 1 or value > 10:
                    raise ValueError('Все оценки должны быть от 1 до 10.')


def calculate_results(scores):
    validate_scores(scores)
    results = []
    details = {}

    for alt_code in ALTERNATIVES:
        criterion_averages = {}
        total = 0

        for criterion_code in WEIGHTS:
            values = scores[alt_code][criterion_code]
            average = sum(values) / len(values)
            criterion_averages[criterion_code] = average
            total = total + average * WEIGHTS[criterion_code]

        details[alt_code] = criterion_averages
        results.append({
            'code': alt_code,
            'name': ALTERNATIVES[alt_code],
            'score': round(total, 2)
        })

    # Сортировка простым циклом: от большего балла к меньшему.
    for i in range(len(results)):
        for j in range(i + 1, len(results)):
            if results[j]['score'] > results[i]['score']:
                temp = results[i]
                results[i] = results[j]
                results[j] = temp

    return results, details


def apply_rules(finance, results):
    income = finance['income']
    essential = finance['essential']
    optional = finance['optional']
    stable = finance['stable']
    goal = finance['goal']
    available = income - essential
    rules = []
    preferred = results[0]['code']

    if stable and available > 0:
        rules.append({'code': 'R1', 'text': 'ЕСЛИ доход стабильный и после обязательных расходов остаются деньги, ТО можно рассмотреть регулярные фиксированные накопления.'})

    if income > 0 and optional / income >= 0.20:
        rules.append({'code': 'R2', 'text': 'ЕСЛИ необязательные расходы составляют не менее 20% дохода, ТО рекомендуется проверить возможность их сокращения.'})

    if available > 0 and optional > 0:
        rules.append({'code': 'R3', 'text': 'ЕСЛИ после обязательных платежей остаются средства и есть необязательные расходы, ТО можно использовать комбинированную стратегию.'})
        score_a3 = 0
        for item in results:
            if item['code'] == 'A3':
                score_a3 = item['score']

        if preferred != 'A3' and results[0]['score'] - score_a3 <= 0.75:
            preferred = 'A3'

    if available <= 0:
        rules.append({'code': 'R4', 'text': 'ЕСЛИ доход не превышает обязательные расходы, ТО нельзя увеличивать фиксированные накопления; сначала нужно пересмотреть бюджет.'})

    if not stable:
        rules.append({'code': 'R5', 'text': 'ЕСЛИ доход нестабильный, ТО рекомендуется гибкая сумма накоплений вместо обязательного фиксированного платежа.'})
        if available > 0:
            preferred = 'A3'
        else:
            preferred = 'A1'

    if goal > 0 and available > 0 and goal > available * 12:
        rules.append({'code': 'R6', 'text': 'ЕСЛИ финансовая цель больше годового доступного остатка, ТО рекомендуется увеличить срок накопления или пересмотреть сумму цели.'})

    if len(results) > 1:
        difference = results[0]['score'] - results[1]['score']
        if difference <= 0.25:
            rules.append({'code': 'R7', 'text': 'ЕСЛИ разница между двумя лучшими рейтингами не превышает 0,25 балла, ТО следует показать обе стратегии и сравнить их критерии.'})

    if len(rules) == 0:
        rules.append({'code': 'R0', 'text': 'Специальные условия не сработали. Рекомендация сформирована по итоговому рейтингу экспертной оценки.'})

    return preferred, rules


def build_explanation(preferred_code, results, details, rules):
    chosen_name = ''
    chosen_score = 0

    for item in results:
        if item['code'] == preferred_code:
            chosen_name = item['name']
            chosen_score = item['score']

    strongest_code = ''
    strongest_value = -1
    second_code = ''
    second_value = -1

    for code in details[preferred_code]:
        value = details[preferred_code][code]
        if value > strongest_value:
            second_value = strongest_value
            second_code = strongest_code
            strongest_value = value
            strongest_code = code
        elif value > second_value:
            second_value = value
            second_code = code

    text = 'Рекомендуемая стратегия: ' + chosen_name + '. '
    text = text + 'Итоговая экспертная оценка: ' + str(round(chosen_score, 2)) + '/10.\n\n'
    text = text + 'Наиболее высокие оценки получены по критериям: '
    text = text + CRITERIA_NAMES[strongest_code] + ' (' + str(round(strongest_value, 2)) + '/10)'

    if second_code != '':
        text = text + ', ' + CRITERIA_NAMES[second_code] + ' (' + str(round(second_value, 2)) + '/10)'

    text = text + '.\n\nСработавшие правила:\n'

    for rule in rules:
        text = text + rule['code'] + ': ' + rule['text'] + '\n'

    text = text + '\nРекомендация носит информационный характер. Перед принятием финансового решения учитывайте обязательные платежи и личные обстоятельства.'
    return text
