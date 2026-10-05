"""Prepare schema-aligned clinical configuration candidates; never publish them."""
import argparse
import json
from pathlib import Path


def candidate(metadata, aml_example=None):
    disease = metadata['use_case']
    names = [variable['name'] for variable in metadata['variables']]
    available = set(names)
    notes = ['Clinical owners must confirm attacker knowledge, sensitive attributes and utility coverage.',
             'Differential privacy must reflect the actual task; false is the non-DP candidate.',
             'Partitioning is deterministic 60/20/20 with seed 42; no validation row is used for training.']
    if disease == 'AML':
        example = aml_example
        privacy = example['privacy_evaluation']
        utility = example['utility_evaluation']
        clinical = [name for name in utility['clinical_variables'] if name in available]
        clinical += [name for name in names if name.startswith('date_of_diagnosis') and name not in clinical]
        genomic = [name for name in utility['genomic_variables'] if name in available]
        known = [name for name in privacy['known_attributes'] if name in available]
        if 'date_of_diagnosis_yr' in available:
            known.append('date_of_diagnosis_yr')
        sensitive = [name for name in privacy['sensitive_attributes'] if name in available and name not in known]
        removed = sorted(set(utility['clinical_variables'] + utility['genomic_variables'] +
                             privacy['known_attributes'] + privacy['sensitive_attributes']) - available)
        notes.append('Absent example columns removed: ' + ', '.join(removed))
        notes.append('Diagnosis date replaced by diagnosis year for attacker knowledge; confirm this assumption.')
        notes.append('Survival is disabled until the clinical owner confirms binary event coding and the duration/stratification columns. The original date endpoint cannot be applied to duration data automatically.')
    elif disease == 'SCD':
        known = [name for name in ('gender', 'date_of_birth_yr', 'Country_hcp') if name in available]
        genomic = [name for name in names if name.startswith('rs') or name == 'HBB_Label']
        clinical = [name for name in names if name not in genomic]
        sensitive = genomic + [name for name in ('kidney_injury', 'splenomegaly', 'sub_orpha_id_scd')
                               if name in available and name not in known]
        notes.append('SCD attacker knowledge and sensitive endpoints are proposed assumptions, not an existing approved disease configuration.')
        notes.append('Confirm scd-u supports these clinical/metabolomic column names before activation.')
    else:
        raise ValueError('Expected AML or SCD metadata')
    if not known or not sensitive:
        raise ValueError('Cannot prepare a candidate without known and sensitive columns')
    evaluation = {'utility_evaluation': {'clinical_variables': clinical, 'genomic_variables': genomic,
                                         'survival_endpoints': []},
                  'privacy_evaluation': {'known_attributes': known, 'sensitive_attributes': sensitive,
                                         'differential_privacy': False, 'split_holdout_data': 0.5,
                                         'tpr_fpr_threshold': [0.1]}}
    return {'draft': True, 'metadata': metadata, 'evaluation': evaluation, 'review_notes': notes}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--aml-example', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    metadata = json.loads(args.metadata.read_text())
    example = json.loads(args.aml_example.read_text()) if args.aml_example else None
    if metadata['use_case'] == 'AML' and example is None:
        parser.error('AML requires --aml-example')
    payload = candidate(metadata, example)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + '\n')
