"""Build the reproducible, defensive analytics notebook series."""
from pathlib import Path

import nbformat as nb

root = Path(__file__).resolve().parents[1]
setup = """from datetime import datetime, timezone
from pathlib import Path
import os, sys
root = Path.cwd()
if root.name == 'notebooks':
    root = root.parent
sys.path.insert(0, str(root))
os.environ.setdefault('MPLBACKEND', 'Agg')
from io import BytesIO
from IPython.display import Image, display
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from apps.api.telemetry import synthetic, normalize
records = list(synthetic(2400, end=datetime(2025, 1, 2, tzinfo=timezone.utc)))
df = pd.DataFrame(records)
df['timestamp'] = pd.to_datetime(df['timestamp'], format='mixed', utc=True)
def show_figure(figure):
    image = BytesIO()
    figure.savefig(image, format='png', bbox_inches='tight', dpi=110)
    display(Image(data=image.getvalue()))
    plt.close(figure)
def chart(values, title, ylabel='Count'):
    ax = values.plot(kind='bar', color='#129aad', title=title, ylabel=ylabel)
    show_figure(ax.figure)
"""
topics = [
("data_collection", "Data collection", "How much telemetry comes from each event category?",
"""display(df[['timestamp','asset','category','protocol']].head())
chart(df.category.value_counts(), 'Events collected by category')
print(f'{len(df):,} records between {df.timestamp.min()} and {df.timestamp.max()}')""",
 "This fixture is generated from seed 43 and anchored at a fixed UTC time. Reserved IP ranges and fictional assets keep the sample reproducible and separate from operational telemetry. The category mix reflects the generator settings."),
("data_cleaning", "Data cleaning", "Which fields fail validation or remain incomplete?",
"""from pydantic import ValidationError
named_sample = records + [dict(records[0]), {'timestamp': 'invalid'}]
clean, problems = [], []
for item in named_sample:
    try:
        clean.append(normalize(item).model_dump(mode='json'))
    except ValidationError as exc:
        problems.extend('.'.join(map(str, e['loc'])) for e in exc.errors(include_input=False))
normalized = pd.DataFrame(clean)
print('Rejected row issues:', problems, 'duplicate normalized rows:', normalized.duplicated().sum())
chart(normalized.isna().sum().sort_values(ascending=False), 'Missing normalized fields')""",
 "Validation rejects the malformed fixture. Optional missing fields can be ordinary, such as an account on network telemetry. Report duplicate rows separately from schema failures."),
("exploratory_data_analysis", "Exploratory data analysis", "How does traffic volume vary across categories and assets?",
"""import seaborn as sns
sns.set_theme(style='whitegrid')
fig, ax = plt.subplots(figsize=(9,4))
sns.boxplot(data=df, x='category', y='bytes', showfliers=False, ax=ax)
ax.set_yscale('log'); ax.tick_params(axis='x', rotation=20)
show_figure(fig)
display(df.groupby('asset').agg(events=('asset','size'),median_bytes=('bytes','median')).sort_values('events',ascending=False))""",
 "Log scale reduces compression from the long right tail. Hidden fliers affect visual layout only. The dashboard reports formal IQR and z-score counts separately."),
("statistical_analysis", "Statistical analysis", "How do IQR and standardized residuals differ for a skewed feature?",
"""from scipy.stats import zscore
x = df.bytes
q1, q3 = x.quantile([.25,.75])
iqr = q3-q1
chart(pd.Series({'1.5× IQR': ((x<q1-1.5*iqr)|(x>q3+1.5*iqr)).sum(), '|Z| > 3': (abs(zscore(x))>3).sum()}), 'Outlier counts by method')
series = df.set_index('timestamp').resample('1h').size()
ax = pd.DataFrame({'observed':series,'4h rolling mean':series.rolling(4,min_periods=1).mean()}).plot(title='Hourly counts and rolling mean')
show_figure(ax.figure)""",
 "Z-score thresholds are descriptive for skewed byte counts and should not be read as Gaussian tail probabilities. Rolling windows aggregate observed hours, including zeros from resampling."),
("feature_engineering", "Feature engineering", "What changes when skewed flow features are logarithmically scaled?",
"""from apps.api.ml import FEATURES, features
flows = [r for r in records if r['category'] in ('network_flow','outbound')]
matrix = pd.DataFrame(features(flows),columns=FEATURES)
fig, axes=plt.subplots(1,2,figsize=(8,3))
pd.Series([r['bytes'] for r in flows]).plot.hist(ax=axes[0],bins=24,title='Raw bytes')
matrix.bytes.plot.hist(ax=axes[1],bins=24,title='Log1p bytes')
show_figure(fig)
display(matrix.describe())""",
 "Telemetry yields duration, total bytes and total packets. Labels, IPs and asset identities are excluded. The fixed transform helps comparability across scale. Missing features skip inference."),
("threat_classification", "Supervised classification", "Which classifier performs best on validation average precision?",
"""import os, subprocess, tempfile, json
with tempfile.TemporaryDirectory() as temp:
    env = {**os.environ,'MODEL_ARTIFACT':str(Path(temp) / 'trial.joblib')}
    results = json.loads(subprocess.check_output([sys.executable,'-m','apps.api.ml'],cwd=root,env=env,text=True))
display(pd.DataFrame(results['comparison']))
chart(pd.DataFrame(results['comparison']).set_index('name').validation_pr_auc,'Validation average precision','Average precision')""",
 "Compare majority, logistic regression, random forest and XGBoost. Candidates fit on the earliest 60%, rank on the next 20% and report metrics on the final 20%. The generated label marks a synthetic volume regime."),
("anomaly_detection", "Unsupervised anomaly detection", "Do rare flow patterns separate under Isolation Forest?",
"""from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score
from apps.api.ml import features
flows = [r for r in sorted(records,key=lambda x:x['timestamp']) if r['category'] in ('outbound','network_flow')]
split=int(len(flows)*.8)
baseline=[row for row in flows[:split] if not row['research_label']]
detector=IsolationForest(random_state=43,contamination=.08).fit(features(baseline))
test=flows[split:]
scores=-detector.decision_function(features(test))
labels=[row['research_label'] for row in test]
print('Held-out average precision:',average_precision_score(labels,scores))
pd.DataFrame({'margin':scores,'label':labels}).boxplot(column='margin',by='label')
show_figure(plt.gcf())""",
 "The reference window is restricted to nominal training data. The margin is a relative anomaly score. Drift in mission traffic can change the alert burden."),
("model_evaluation", "Model evaluation", "Which errors occur on the chronological holdout?",
"""import json
metadata=json.loads((root/'docs'/'model-results.json').read_text(encoding='utf-8-sig'))
metrics=metadata['metrics']
display(pd.DataFrame(metrics['confusion'],index=['Actual nominal','Actual spike'],columns=['Predicted nominal','Predicted spike']))
curve=pd.DataFrame(metadata['pr_curve'],columns=['Recall','Precision'])
ax=curve.plot(x='Recall',y='Precision',title='Held-out precision–recall curve')
show_figure(ax.figure)
display(pd.Series({k:v for k,v in metrics.items() if isinstance(v,(float,int))}))""",
 "Average precision and false-positive rate summarize complementary properties at different thresholds. Read the confusion matrix in the context of class prevalence. The held-out set is synthetic, limiting generalization."),
("security_and_business_insights", "Security and business insights", "Where should an analyst validate data and review anomalies first?",
"""observed=df.groupby('asset').agg(records=('asset','size'),bytes=('bytes','sum'),
                                 auth_failures=('category',lambda x:(x=='auth_failure').sum()))
display(observed.sort_values('auth_failures',ascending=False))
chart(observed.auth_failures.sort_values(ascending=False),'Authentication failures by registered asset')
print('Observed nominal/spike labels for flow experiments only:',df.research_label.value_counts().to_dict())""",
 "The synthetic authentication burst is concentrated by design. In practice, confirm ownership and corroborate closely timed events before escalation. Relative severity and model margins are triage inputs.")
]
for i,(slug,title,question,code,assessment) in enumerate(topics,1):
    path=root/"notebooks"/f"{i:02d}_{slug}.ipynb"
    path.parent.mkdir(exist_ok=True)
    notebook=nb.v4.new_notebook(metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"}})
    notebook.cells=[nb.v4.new_markdown_cell(f"# {title}\n\n{question}\n\nDataset: controlled ThreatLens synthetic telemetry, seed 43."),
                    nb.v4.new_code_cell(setup),nb.v4.new_code_cell(code),
                    nb.v4.new_markdown_cell("## Interpretation and limitations\n\n"+assessment)]
    nb.write(notebook,path)
