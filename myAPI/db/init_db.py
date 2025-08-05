from db.database import Base, engine
from models import user, video, comment, token, video_format

print("Création des tables...")
Base.metadata.create_all(bind=engine)
print("Tables créées avec succès !")
