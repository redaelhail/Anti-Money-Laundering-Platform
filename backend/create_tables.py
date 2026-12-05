from app.database import engine, Base
from app.models.control_mission import Mission, MissionDocument, ActionPlan

print("Creating tables...")
Base.metadata.create_all(bind=engine)
print("Tables created successfully.")
