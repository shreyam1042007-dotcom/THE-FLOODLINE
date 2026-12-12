from flask import Flask, render_template, jsonify, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import random, os

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'floodline-demo-key')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///floodline.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

class DrainageLocation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    area = db.Column(db.String(100), nullable=False)
    water_level = db.Column(db.Float, default=25)
    flow_rate = db.Column(db.Float, default=12)
    rainfall = db.Column(db.Float, default=0)
    risk = db.Column(db.String(20), default='Normal')
    lat = db.Column(db.Float, nullable=False)
    lng = db.Column(db.Float, nullable=False)

class SensorReading(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    location_id = db.Column(db.Integer, db.ForeignKey('drainage_location.id'), nullable=False)
    water_level = db.Column(db.Float, nullable=False)
    flow_rate = db.Column(db.Float, nullable=False)
    rainfall = db.Column(db.Float, nullable=False)
    risk = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Alert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    location_id = db.Column(db.Integer, db.ForeignKey('drainage_location.id'), nullable=False)
    risk = db.Column(db.String(20), nullable=False)
    message = db.Column(db.String(250), nullable=False)
    status = db.Column(db.String(20), default='Open')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    location = db.relationship('DrainageLocation')

class MaintenanceTask(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    location_id = db.Column(db.Integer, db.ForeignKey('drainage_location.id'), nullable=False)
    assigned_to = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(250), nullable=False)
    status = db.Column(db.String(20), default='Pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    location = db.relationship('DrainageLocation')

def classify(water, flow, rain):
    # Illustrative demo thresholds only; calibrate with field data before deployment.
    if water >= 85 and flow <= 3: return 'Critical'
    if water >= 65 and flow <= 5: return 'High'
    if water >= 60 or (rain >= 25 and water >= 50): return 'Warning'
    return 'Normal'

@app.route('/')
def dashboard():
    locations = DrainageLocation.query.order_by(DrainageLocation.code).all()
    alerts = Alert.query.filter_by(status='Open').order_by(Alert.created_at.desc()).limit(5).all()
    counts = {r: DrainageLocation.query.filter_by(risk=r).count() for r in ['Normal','Warning','High','Critical']}
    return render_template('dashboard.html', locations=locations, alerts=alerts, counts=counts)

@app.route('/monitoring')
def monitoring(): return render_template('monitoring.html', locations=DrainageLocation.query.order_by(DrainageLocation.code).all())
@app.route('/alerts')
def alerts(): return render_template('alerts.html', alerts=Alert.query.order_by(Alert.created_at.desc()).all())
@app.route('/map')
def risk_map(): return render_template('map.html')
@app.route('/maintenance', methods=['GET','POST'])
def maintenance():
    if request.method == 'POST':
        db.session.add(MaintenanceTask(location_id=int(request.form['location_id']), assigned_to=request.form['assigned_to'], description=request.form['description']))
        db.session.commit(); flash('Maintenance task created.', 'success'); return redirect(url_for('maintenance'))
    return render_template('maintenance.html', tasks=MaintenanceTask.query.order_by(MaintenanceTask.created_at.desc()).all(), locations=DrainageLocation.query.all())
@app.route('/maintenance/<int:task_id>/complete', methods=['POST'])
def complete_task(task_id):
    task = db.get_or_404(MaintenanceTask, task_id); task.status='Completed'; db.session.commit(); flash('Task marked completed.', 'success'); return redirect(url_for('maintenance'))
@app.route('/alerts/<int:alert_id>/resolve', methods=['POST'])
def resolve_alert(alert_id):
    alert = db.get_or_404(Alert, alert_id); alert.status='Resolved'; db.session.commit(); flash('Alert resolved.', 'success'); return redirect(url_for('alerts'))
@app.route('/reports')
def reports():
    readings = SensorReading.query.order_by(SensorReading.created_at.desc()).limit(100).all()
    return render_template('reports.html', readings=readings)
@app.route('/api/locations')
def api_locations():
    return jsonify([dict(id=x.id, code=x.code, name=x.name, area=x.area, water_level=x.water_level, flow_rate=x.flow_rate, rainfall=x.rainfall, risk=x.risk, lat=x.lat, lng=x.lng) for x in DrainageLocation.query.all()])
@app.route('/api/locations', methods=['POST'])
def create_location():
    data = request.get_json(silent=True) or {}
    try:
        lat = float(data.get('lat')); lng = float(data.get('lng'))
    except (TypeError, ValueError):
        return jsonify(success=False, error='Valid lat and lng are required.'), 400
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return jsonify(success=False, error='Coordinates out of range.'), 400
    name = (data.get('name') or '').strip()[:120]
    if not name:
        return jsonify(success=False, error='A name is required.'), 400
    area = (data.get('area') or '').strip()[:100] or 'Unspecified'
    n = (db.session.query(db.func.max(DrainageLocation.id)).scalar() or 0) + 1
    while DrainageLocation.query.filter_by(code=f'DR-{n:03d}').first():
        n += 1
    loc = DrainageLocation(code=f'DR-{n:03d}', name=name, area=area, lat=lat, lng=lng)
    db.session.add(loc); db.session.commit()
    return jsonify(success=True, id=loc.id, code=loc.code)

@app.route('/api/locations/<int:loc_id>', methods=['DELETE'])
def delete_location(loc_id):
    loc = db.get_or_404(DrainageLocation, loc_id)
    SensorReading.query.filter_by(location_id=loc.id).delete()
    Alert.query.filter_by(location_id=loc.id).delete()
    MaintenanceTask.query.filter_by(location_id=loc.id).delete()
    db.session.delete(loc); db.session.commit()
    return jsonify(success=True)

@app.route('/api/simulate', methods=['POST'])
def simulate():
    selected = request.json.get('location_id') if request.is_json else None
    query = DrainageLocation.query.filter_by(id=selected) if selected else DrainageLocation.query
    updated=[]
    for loc in query.all():
        loc.water_level = round(random.uniform(25, 98), 1)
        loc.flow_rate = round(random.uniform(1, 18), 1)
        loc.rainfall = round(random.uniform(0, 45), 1)
        loc.risk = classify(loc.water_level, loc.flow_rate, loc.rainfall)
        db.session.add(SensorReading(location_id=loc.id, water_level=loc.water_level, flow_rate=loc.flow_rate, rainfall=loc.rainfall, risk=loc.risk))
        if loc.risk in ('High','Critical'):
            db.session.add(Alert(location_id=loc.id, risk=loc.risk, message=f'{loc.risk} risk detected from simulated readings.'))
        updated.append(loc.code)
    db.session.commit()
    return jsonify(success=True, updated=updated)

@app.cli.command('init-db')
def init_db():
    db.create_all()
    print('Database tables created. No sample data - add real monitoring points on the Risk Map.')

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
