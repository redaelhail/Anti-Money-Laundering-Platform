# Continuous Screening Implementation Guide

## Overview

The Continuous Screening feature allows users to subscribe entities to watchlists and receive automatic alerts when they appear in sanctions, PEP (Politically Exposed Persons), or adverse media updates. This document outlines the complete implementation including backend services, frontend components, and operational procedures.

## Architecture

### Backend Components

1. **Database Models** (`backend/app/models/`)
   - `watchlist.py` - Watchlist management
   - `monitored_entity.py` - Entities being monitored
   - `alert.py` - Alert generation and management

2. **API Endpoints** (`backend/app/api/v1/endpoints/watchlists.py`)
   - Watchlist CRUD operations
   - Entity monitoring management
   - Alert review and management

3. **Background Services** (`backend/app/services/`)
   - `continuous_screening_service.py` - Core screening logic
   - `notification_service.py` - Email and alert notifications
   - `celery_app.py` - Task queue configuration
   - `celery_tasks.py` - Periodic screening tasks

### Frontend Components

1. **WatchlistManager** - Main watchlist overview and management
2. **MonitoredEntities** - Entity subscription and configuration
3. **AlertsDashboard** - Alert review and action interface

## Database Schema

### Watchlists Table
```sql
CREATE TABLE watchlists (
    id SERIAL PRIMARY KEY,
    name VARCHAR NOT NULL,
    description TEXT,
    user_id INTEGER REFERENCES users(id),
    status watchlist_status DEFAULT 'active',
    watchlist_type watchlist_type DEFAULT 'sanctions',
    check_frequency_hours INTEGER DEFAULT 24,
    last_checked TIMESTAMP,
    next_check TIMESTAMP,
    email_notifications BOOLEAN DEFAULT true,
    alert_threshold INTEGER DEFAULT 70,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
```

### Monitored Entities Table
```sql
CREATE TABLE monitored_entities (
    id SERIAL PRIMARY KEY,
    watchlist_id INTEGER REFERENCES watchlists(id),
    name VARCHAR NOT NULL,
    entity_type entity_type DEFAULT 'person',
    aliases JSON,
    birth_date VARCHAR,
    nationality VARCHAR,
    country VARCHAR,
    passport_number VARCHAR,
    national_id VARCHAR,
    registration_number VARCHAR,
    status monitoring_status DEFAULT 'active',
    exact_match_only BOOLEAN DEFAULT false,
    minimum_score INTEGER DEFAULT 70,
    added_at TIMESTAMP DEFAULT NOW(),
    last_checked TIMESTAMP,
    last_match_score INTEGER,
    total_alerts INTEGER DEFAULT 0,
    notes TEXT,
    tags JSON
);
```

### Alerts Table
```sql
CREATE TABLE alerts (
    id SERIAL PRIMARY KEY,
    watchlist_id INTEGER REFERENCES watchlists(id),
    monitored_entity_id INTEGER REFERENCES monitored_entities(id),
    alert_type alert_type NOT NULL,
    severity alert_severity DEFAULT 'medium',
    status alert_status DEFAULT 'new',
    matched_entity_name VARCHAR NOT NULL,
    match_score FLOAT NOT NULL,
    previous_score FLOAT,
    sanctions_data JSON,
    data_source VARCHAR,
    list_type VARCHAR,
    title VARCHAR NOT NULL,
    description TEXT,
    risk_assessment TEXT,
    triggered_at TIMESTAMP DEFAULT NOW(),
    reviewed_at TIMESTAMP,
    acknowledged_at TIMESTAMP,
    reviewed_by INTEGER REFERENCES users(id),
    review_notes TEXT,
    action_taken VARCHAR,
    email_sent BOOLEAN DEFAULT false,
    email_sent_at TIMESTAMP
);
```

## API Endpoints

### Watchlist Management

#### Create Watchlist
```
POST /api/v1/monitoring/watchlists
Content-Type: application/json
Authorization: Bearer <token>

{
    "name": "High Risk Customers",
    "description": "Monitor high-risk customer entities",
    "watchlist_type": "sanctions",
    "check_frequency_hours": 24,
    "email_notifications": true,
    "alert_threshold": 70
}
```

#### Get Watchlists
```
GET /api/v1/monitoring/watchlists
Authorization: Bearer <token>
```

#### Update Watchlist
```
PUT /api/v1/monitoring/watchlists/{watchlist_id}
Content-Type: application/json
Authorization: Bearer <token>

{
    "status": "paused",
    "check_frequency_hours": 12
}
```

### Entity Monitoring

#### Add Entity to Watchlist
```
POST /api/v1/monitoring/watchlists/{watchlist_id}/entities
Content-Type: application/json
Authorization: Bearer <token>

{
    "name": "John Smith",
    "entity_type": "person",
    "birth_date": "1980-01-01",
    "nationality": "US",
    "aliases": ["Johnny Smith", "J. Smith"],
    "minimum_score": 80,
    "exact_match_only": false
}
```

#### Get Monitored Entities
```
GET /api/v1/monitoring/watchlists/{watchlist_id}/entities
Authorization: Bearer <token>
```

### Alert Management

#### Get Alerts
```
GET /api/v1/monitoring/alerts?status=new&severity=high
Authorization: Bearer <token>
```

#### Update Alert Status
```
PUT /api/v1/monitoring/alerts/{alert_id}
Content-Type: application/json
Authorization: Bearer <token>

{
    "status": "acknowledged",
    "review_notes": "Reviewed and confirmed as false positive",
    "action_taken": "Added to whitelist"
}
```

## Background Processing

### Celery Configuration

The system uses Celery for background task processing:

1. **Continuous Screening Task** - Runs every 5 minutes to check due watchlists
2. **Alert Notifications** - Sends email notifications for new alerts
3. **Cleanup Tasks** - Removes old acknowledged alerts
4. **Schedule Updates** - Maintains watchlist check schedules

### Starting Background Services

1. **Start Redis** (required for Celery broker):
```bash
redis-server
```

2. **Start Celery Worker**:
```bash
cd backend
python start_celery.py worker
```

3. **Start Celery Beat Scheduler**:
```bash
cd backend
python start_celery.py beat
```

4. **Start Both Together**:
```bash
cd backend
python start_celery.py both
```

5. **Optional: Start Flower Monitoring**:
```bash
cd backend
python start_celery.py flower
# Access at http://localhost:5555
```

## Frontend Integration

### Navigation Integration

The continuous screening interface is integrated into the main application navigation:

```typescript
{ id: 'continuous', label: 'Continuous Screening', icon: Activity }
```

### Component Structure

1. **Main View** (`ContinuousScreeningView`)
   - Sub-navigation between watchlists, entities, and alerts
   - State management for selected watchlist
   - Coordination between components

2. **Watchlist Manager** (`WatchlistManager`)
   - Watchlist creation and management
   - Status controls (active/paused)
   - Overview cards with metrics

3. **Monitored Entities** (`MonitoredEntities`)
   - Entity subscription interface
   - Detailed entity configuration
   - Status monitoring

4. **Alerts Dashboard** (`AlertsDashboard`)
   - Alert filtering and search
   - Detail view with actions
   - Review workflow

## Configuration

### Environment Variables

Add to your `.env` file:

```env
# Redis Configuration (for Celery)
REDIS_URL=redis://localhost:6379

# Email Configuration (for notifications)
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=your-app-password
FROM_EMAIL=noreply@sanctionsguard.com

# Screening Configuration
DEFAULT_CHECK_FREQUENCY=24
DEFAULT_ALERT_THRESHOLD=70
MAX_ENTITIES_PER_WATCHLIST=1000
```

### Database Migration

Apply the database migration:

```bash
cd backend
alembic upgrade head
```

## Operational Procedures

### Creating a Watchlist

1. Navigate to "Continuous Screening" in the main menu
2. Click "New Watchlist"
3. Configure:
   - Name and description
   - Type (sanctions, PEP, adverse media, custom)
   - Check frequency (1-168 hours)
   - Alert threshold (0-100%)
   - Email notifications (on/off)

### Adding Entities

1. Select a watchlist
2. Navigate to "Monitored Entities" tab
3. Click "Add Entity"
4. Provide:
   - Basic information (name, type)
   - Identifying details (birth date, nationality, etc.)
   - Screening configuration (score thresholds, exact match)
   - Notes and tags for organization

### Managing Alerts

1. Navigate to "Alerts" tab
2. Use filters to find relevant alerts:
   - Status (new, reviewed, acknowledged, etc.)
   - Severity (critical, high, medium, low)
   - Search by entity name or description
3. Review alert details:
   - Match information and score
   - Risk assessment
   - Source data
4. Take action:
   - Update status
   - Add review notes
   - Document actions taken

### Monitoring Performance

1. **Celery Flower Dashboard** - Monitor task execution at `http://localhost:5555`
2. **Application Logs** - Check for screening errors and performance
3. **Database Metrics** - Monitor alert volumes and processing times

## Troubleshooting

### Common Issues

1. **Celery Not Processing Tasks**
   - Check Redis connection
   - Verify Celery worker is running
   - Check task queue status in Flower

2. **No Alerts Generated**
   - Verify watchlist is active
   - Check entity minimum scores
   - Review API connectivity to data sources

3. **Email Notifications Not Sent**
   - Verify SMTP configuration
   - Check email credentials
   - Review notification service logs

4. **High Memory Usage**
   - Adjust Celery concurrency settings
   - Implement result cleanup
   - Monitor entity count per watchlist

### Performance Optimization

1. **Batch Processing** - Process multiple entities together
2. **Caching** - Cache API responses for common queries
3. **Database Indexing** - Add indexes on frequently queried fields
4. **Rate Limiting** - Implement rate limits for external API calls

## Security Considerations

1. **Data Protection** - Encrypt sensitive entity information
2. **Access Control** - Implement proper user permissions
3. **Audit Logging** - Track all watchlist and alert actions
4. **API Security** - Secure external API communications

## Future Enhancements

1. **Machine Learning** - Improve matching algorithms
2. **Real-time Updates** - WebSocket-based live alerts
3. **Advanced Analytics** - Trending and pattern analysis
4. **Integration APIs** - Third-party system integration
5. **Mobile App** - Mobile alert notifications

## Support

For issues or questions:
1. Check application logs
2. Review Celery task status
3. Verify configuration settings
4. Contact system administrator

## API Documentation

Full API documentation is available at `/api/v1/docs` when the application is running.