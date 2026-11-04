from flask import render_template, request, redirect, url_for, flash
from flask_login import login_required
import pandas as pd

def recommend_route(app, places_df):
    @app.route('/recommend', methods=['POST'])
    @login_required
    def recommend():
        selected_partner = request.form.get('partner')
        selected_category = request.form.get('category')

        if not selected_partner:
            flash('Harap pilih dengan siapa Anda akan berwisata.', 'danger')
            return redirect(url_for('main.index'))

        if not selected_category:
            flash('Harap pilih kategori wisata.', 'danger')
            return redirect(url_for('main.index'))

        # normalize partner value to lowercase for comparison
        sel = selected_partner.strip().lower()

        # Filter tempat berdasarkan kategori yang dipilih dan urutkan berdasarkan rating
        base_recommendations = places_df[places_df['Category'] == selected_category].sort_values(
            by='Rating', ascending=False
        ).head(20).to_dict('records')

        # Filter rekomendasi berdasarkan partner dan kualitas tempat
        filtered_recommendations = []
        for rec in base_recommendations:
            # Cek partner dari data CSV
            if rec.get('partner', '').strip().lower() == sel:
                filtered_recommendations.append(rec)
                continue
                
            # Jika tidak ada match langsung dari CSV, gunakan heuristics berdasarkan
            # deskripsi dan kategori tempat untuk setiap tipe partner
            desc = str(rec.get('Description', '')).lower()
            category = str(rec.get('Category', '')).lower()
            rating = float(rec.get('Rating', 0))
            
            if sel == 'sendiri':
                if (any(k in desc for k in ('aman', 'mudah', 'akses', 'tenang', 'sepi', 'private')) or
                    'cagar alam' in category or 'museum' in category) and rating >= 4.0:
                    filtered_recommendations.append(rec)
                    
            elif sel == 'teman':
                if (any(k in desc for k in ('seru', 'petualangan', 'camping', 'foto', 'wisata malam', 'hiburan', 'hangout')) or
                    'taman hiburan' in category or 'kuliner' in category) and rating >= 4.0:
                    filtered_recommendations.append(rec)
                    
            elif sel == 'keluarga':
                if (any(k in desc for k in ('keluarga', 'anak', 'nyaman', 'parkir', 'ramah anak', 'fasilitas', 'aman')) or
                    'taman hiburan' in category or 'budaya' in category) and rating >= 4.2:
                    filtered_recommendations.append(rec)

        # Jika tidak ada yang cocok setelah filter, ambil tempat dengan rating tertinggi dari kategori yang dipilih
        if not filtered_recommendations:
            filtered_recommendations = places_df[
                (places_df['Category'] == selected_category) & 
                (places_df['Rating'] >= 4.0)
            ].sort_values(by='Rating', ascending=False).head(10).to_dict('records')

        # Batasi ke 10 rekomendasi terbaik
        filtered_recommendations = filtered_recommendations[:10]

        # Render dengan category dan partner
        return render_template('recommendations.html', 
                            category=selected_category,
                            partner=selected_partner,
                            recommendations=filtered_recommendations)
                            
    return recommend