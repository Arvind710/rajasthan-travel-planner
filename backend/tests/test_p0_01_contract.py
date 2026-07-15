import os
import re
import pytest

from app.models.traveller import TravellerProfile

def get_all_fields(model_cls):
    fields = set()
    for field_name, field in model_cls.model_fields.items():
        fields.add(field_name)
        if hasattr(field.annotation, 'model_fields'):
            fields.update(get_all_fields(field.annotation))
    return fields

@pytest.mark.phase0
def test_p0_01_contract_completeness():
    docs_path = os.path.join(os.path.dirname(__file__), '..', '..', 'Docs', 'problemstatement1.md')
    assert os.path.exists(docs_path), f"Docs file not found at {docs_path}"

    with open(docs_path, 'r', encoding='utf-8') as f:
        content = f.read()

    # Extract text from 5.1 to 5.7 only
    section_5_match = re.search(r'### 5\.1.*?(?=## 6\.)', content, re.DOTALL)
    assert section_5_match, "Could not find Section 5 in problem statement"
    section_5_text = section_5_match.group()

    # Extract tables from 5.1 to 5.6
    # Find all table rows
    table_rows = re.findall(r'\|(.*?)\|.*?\|.*?\|', section_5_text)
    variables = []
    for row in table_rows:
        var = row.strip()
        if var and var != 'Variable' and not var.startswith('---'):
            variables.append(var)

    # Extract 5.7 bullet points
    section_5_7 = re.search(r'### 5\.7 Contextual.*', section_5_text, re.DOTALL)
    if section_5_7:
        bullets = re.findall(r'- \*\*([^*]+)\*\*', section_5_7.group())
        variables.extend(bullets)

    # Normalize variables to field names
    # Mapping of specific markdown text to python field names when simple normalization isn't enough
    normalization_map = {
        "Origin city & country": "origin",
        "Entry / exit preferences": "entry_exit_prefs",
        "Total budget & currency": "total_budget",
        "Per-category comfort bands": "comfort_bands",
        "Payment preferences": "payment_prefs",
        "Guided ↔ independent": "guided_independent",
        "Morning person / night owl": "morning_night",
        "Must-have amenities": "must_have_amenities",
        "Location preference": "location_pref",
        "One-splurge-night flag": "one_splurge_night",
        "Desert camp preference": "desert_camp_pref",
        "Intercity mode preference": "intercity_mode",
        "Max drive tolerance per day": "max_drive_hours_per_day",
        "Road-trip appetite": "road_trip_appetite",
        "Intracity preference": "intracity_pref",
        "Arrival/departure buffers": "arrival_departure_buffers",
        "Season & weather forecast": "season_weather",
        "Festival & event calendar": "festival_calendar",
        "Monument operational data": "monument_data",
        "Wildlife park windows": "wildlife_windows",
        "Local realities": "local_realities",
        "Group size & composition": "group_composition",
        "Nationality / residency": "nationality",
        "Health considerations": "health",
        "Solo-female-traveller mode": "solo_female_mode",
        "Dietary profile": "dietary",
        "Star / quality band": "star_band",
        "Prior India / Rajasthan experience": "prior_experience",
        "Ethical preferences": "ethical_prefs",
        "Languages spoken": "languages",
        "Nightlife & evening style": "nightlife_style",
        "Mobility & accessibility": "mobility"
    }

    normalized_vars = set()
    for var in variables:
        if var in normalization_map:
            normalized_vars.add(normalization_map[var])
        else:
            norm = re.sub(r'[^a-z0-9]', '_', var.lower())
            norm = re.sub(r'_+', '_', norm).strip('_')
            normalized_vars.add(norm)

    model_fields = get_all_fields(TravellerProfile)
    
    missing = normalized_vars - model_fields
    assert not missing, f"Missing fields in TravellerProfile: {missing}"
