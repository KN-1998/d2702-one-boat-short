"""Extract report figures from the published public result tables."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory


RESULTS = Path(__file__).resolve().parents[1] / 'results'
FIELDS = ('question', 'source_file', 'source_row', 'source_column', 'value', 'unit', 'interpretation')
DIRECTIONS = (('BI', 'SEA'), ('BI', 'BI'), ('BR', 'SEA'), ('BR', 'BR'))


def select(results, question, filename, keys, columns, interpretation, *, paired_by=None, blank_labels=None):
    with (results / filename).open(encoding='utf-8', newline='') as stream:
        source_rows = list(csv.DictReader(stream))

    selected = []
    for key in keys:
        label = ', '.join(f'{field}={value}' for field, value in key.items())
        matches = [row for row in source_rows if all(row[field] == value for field, value in key.items())]
        if len(matches) != 1:
            raise ValueError(f'{filename}: expected one row for {label}, found {len(matches)}')
        selected.append((label, matches[0]))

    if paired_by:
        fingerprints = {row[paired_by] for _, row in selected}
        if len(fingerprints) != 1 or '' in fingerprints:
            raise ValueError(f'{filename}: selected comparisons do not share {paired_by}')

    for label, row in selected:
        for column, unit in columns.items():
            value = row[column]
            if value == '':
                if blank_labels is None or column not in blank_labels:
                    raise ValueError(f'{filename}: {label} has no value for {column}')
                value = blank_labels[column]
            yield (question, f'results/{filename}', label, column, value, unit, interpretation)


def evidence_rows(results):
    yield from select(results, 'Q1', 'cases.csv', [{'case': 'isolate_none'}],
                      {'scheduled': 'sailings', 'complete': 'people', 'in_transit': 'people'},
                      'Normal 96-hour scenario; completions end at the ferry destination.')
    yield from select(results, 'Q1', 'final_cohorts.csv',
                      [{'case': 'normal', 'route': route, 'origin': origin, 'mode': mode}
                       for route, origin in DIRECTIONS for mode in ('walk', 'vehicle_party')],
                      {'arrived_people': 'people', 'completed_people': 'people',
                       'arrived_vehicles': 'vehicles', 'wait_person_min': 'person-minutes'},
                      'Model cohorts by direction and travel mode; vehicles and people are separate.')

    disruption_cases = ('surge_only', 'surge_vessels', 'surge_S1', 'combined', 'combined_early_S1', 'combined_S3')
    yield from select(results, 'Q2', 'final_disruption_summary.csv',
                      [{'case': case} for case in disruption_cases],
                      {'arrivals': 'people', 'completed': 'people', 'sailed': 'sailings',
                       'wait_person_min': 'person-minutes'},
                      'The same modeled arrivals are used in all selected disruption runs.', paired_by='demand_sha256')
    yield from select(results, 'Q2', 'final_disruption_directions.csv',
                      [{'case': 'combined', 'route': route, 'origin': origin} for route, origin in DIRECTIONS],
                      {'car_max_gap_min': 'minutes', 'recovery_delay_min': 'minutes'},
                      'Recovery is direction-specific and timed after the final physical restriction ends.')
    yield from select(results, 'Q2', 'final_connections.csv',
                      [{'case': case} for case in ('surge_only', 'combined')],
                      {'tested': 'conditional connection opportunities',
                       'missed_original': 'conditional connection opportunities'},
                      'Clock-only onward test with assumed transfer time; traveler connections were unobserved.',
                      paired_by='demand_sha256')

    yield from select(results, 'Q3', 'cases.csv',
                      [{'case': case} for case in ('fixed_V0P0', 'lendBI_V0P0', 'lendBR_V0P0')],
                      {'exposure_min': 'person-minutes', 'BI_car_max_day_gap': 'minutes',
                       'BR_car_max_day_gap': 'minutes'},
                      'Central scenario with no charter; the route gap is the worst daytime direction.')

    charter_packages = ('reserve', 'one_foot', 'two_foot', 'reserve_one_foot', 'reserve_two_foot')
    yield from select(results, 'Q4', 'q4_mobilization_grid.csv',
                      [{'environment': 'central', 'package': package, 'mobilize_hours_after_outage': '8'}
                       for package in charter_packages],
                      {'saved_wait_person_min': 'person-minutes', 'BR_car_max': 'minutes',
                       'BR_passenger_max': 'minutes'},
                      'Common eight-hour readiness case; savings are relative to the same no-charter baseline.')

    yield from select(results, 'Q5', 'q5_summary.csv',
                      [{'scenario': 'central', 'policy': policy} for policy in ('fixed', 'adaptive', 'guarded')],
                      {'wait_person_min': 'person-minutes', 'delta_wait_vs_fixed': 'person-minutes',
                       'BI_car_target_met': '0/1', 'BR_car_target_met': '0/1', 'loan_departures': 'sailings'},
                      'The 165-minute model target applies to both directions on each route.', paired_by='paired_input_sha256')
    yield from select(results, 'Q5', 'q5_access_directions.csv',
                      [{'scenario': 'overlap_S3_10m', 'trial': 'all_advance_0m', 'route': route, 'origin': origin}
                       for route, origin in DIRECTIONS],
                      {'car_max_gap_min': 'minutes', 'waiting': 'people', 'queue_recovery_status': 'status'},
                      'Waiting is measured at hour 96; recovery compares with the same-arrival reference.')
    yield from s2_timing_rows(results)

    yield from select(results, 'BR2 example', 'q5_bremerton_audit.csv',
                      [{'role': 'post_reopening_leg', 'minute': '4145', 'hull': 'BR2'}],
                      {'load_start': 'model minutes', 'ready_after': 'model minutes',
                       'before_people': 'people', 'before_cars': 'vehicles', 'boarded_people': 'people',
                       'boarded_cars': 'vehicles', 'after_people': 'people', 'after_cars': 'vehicles'},
                      'Day 3 at 21:05, Seattle to Bremerton; counts describe this sailing and its queue.')


def s2_timing_rows(results):
    trials = ('all_advance_5m', 'all_at_closure_5m')
    center = [{'scenario': 'center_S1_5m', 'trial': trial} for trial in trials]
    yield from select(results, 'Q5', 'q5_access_inputs.csv', center,
                      {'confirmation_at_min': 'model minutes', 'extra_s2_operation_min': 'minutes per S2 operation'},
                      'Same physical and demand scenario with fixed assignments and full-fleet permission.',
                      paired_by='block_sha256')
    yield from select(results, 'Q5', 'q5_access_summary.csv', center,
                      {'sailed': 'sailings', 's2_calls': 'sailings', 'completed': 'people',
                       'wait_person_min': 'person-minutes', 'directions_target_missed': 'directions'},
                      'The frozen sequential dispatcher is compared at two permission times.')
    yield from select(results, 'Q5', 'q5_access_directions.csv',
                      [dict(key, route=route, origin=origin) for key in center for route, origin in DIRECTIONS],
                      {'car_max_gap_min': 'minutes', 'wait_person_min': 'person-minutes',
                       'queue_recovery_status': 'status'},
                      'Waiting, vehicle-service gaps, and queue recovery are reported by direction.')

    call_keys = [dict(key, minute=minute, route='BR', origin='BR')
                 for key in center for minute in ('3550', '3690')]
    without_access = dict(scenario='center_S1_5m', trial='none', minute='3550', route='BR', origin='BR')
    yield from select(results, 'Q5', 'q5_access_call_changes.csv', [without_access, *call_keys],
                      {'trial_hull': 'vessel'},
                      'A present change record with an empty trial hull means the sailing did not run.',
                      blank_labels={'trial_hull': 'not sailed'})
    sailed_calls = [dict(key, minute=minute, route='BR', origin='BR')
                    for key, minute in zip(center, ('3550', '3690'))]
    yield from select(results, 'Q5', 'q5_access_call_changes.csv', sailed_calls,
                      {'trial_destination_berth': 'berth', 'trial_load_start': 'model minutes',
                       'trial_ready_after': 'model minutes'},
                      'Recorded loading and ready times for the sailings that ran.')


def write_evidence(results=RESULTS):
    records = list(evidence_rows(results))
    destination = results / 'report_evidence.csv'
    with TemporaryDirectory(prefix='report-evidence-', dir=results) as tmp:
        draft = Path(tmp) / destination.name
        with draft.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(FIELDS)
            writer.writerows(records)
        draft.replace(destination)
    return len(records)


if __name__ == '__main__':
    print(f'Report evidence rows: {write_evidence()}')
