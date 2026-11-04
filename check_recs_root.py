from app import app, places_df, get_recommendations, get_cf_recommendations, merge_content_and_cf
import json

PID = 63

with app.app_context():
    row = places_df[places_df['Place_Id'] == PID]
    if row.empty:
        print('PLACE_NOT_FOUND')
    else:
        name = row.iloc[0]['Place_Name']
        print('Place_Id:', PID)
        print('Place_Name:', name)
        similar = get_recommendations(name)
        cf = get_cf_recommendations(PID)
        hybrid = merge_content_and_cf(similar, cf, alpha=0.6, top_n=10)
        print('Similar count:', len(similar))
        print(json.dumps(similar[:10], ensure_ascii=False, indent=2))
        print('CF count:', len(cf))
        print(json.dumps(cf[:10], ensure_ascii=False, indent=2))
        print('Hybrid count:', len(hybrid))
        print(json.dumps(hybrid[:10], ensure_ascii=False, indent=2))
