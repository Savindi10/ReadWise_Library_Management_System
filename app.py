# import libraries
from flask import Flask, jsonify, request, session, render_template, redirect, url_for, flash
from flask_cors import CORS, cross_origin  
import bcrypt
import pymysql


# Flask app Setup
app = Flask(__name__)
app.secret_key = 'yoursecretkey'  # Required for sessions
CORS(app, supports_credentials=True)  # Enable CORS for frontend


# connect to MYSQL (MySql connection)
db = pymysql.connect(
    host="localhost",
    user="root",
    password="Passw0rD",
    database="library_db",
    cursorclass=pymysql.cursors.DictCursor
)

# Home route
@app.route('/')
def home():
    return 'Library API is working!'

# Login page (GET)
@app.route('/login', methods=['GET'])
def login_page():
    return render_template('login.html')

# Login form handler (POST)
@app.route('/login', methods=['POST'])
def login():
    email = request.form['email']
    password = request.form['password']

    cursor = db.cursor(pymysql.cursors.DictCursor)
    cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
    user = cursor.fetchone()
    cursor.close()

    if user and bcrypt.checkpw(password.encode('utf-8'), user['password'].encode('utf-8')):
        session['email'] = user['email']
        session['role'] = user['role']
        flash("Logged in as {}".format(user['role']))

        if user['role'] == 'admin':
            return redirect(url_for('admin_dashboard'))
        else:
            return redirect(url_for('student_dashboard'))
    else:
        flash('Invalid email or password')
        return redirect(url_for('login_page'))

# Admin dashboard
@app.route('/admin')
def admin_dashboard():
    if 'email' not in session or session.get('role') != 'admin':
        return redirect(url_for('login_page'))

    # Get current page number from query string
    page = request.args.get('page', 1, type=int)
    per_page = 10
    offset = (page - 1) * per_page

    cursor = db.cursor(pymysql.cursors.DictCursor)

    # Get total book count
    cursor.execute("SELECT COUNT(*) as count FROM books")
    total_books = cursor.fetchone()['count']
    total_pages = (total_books + per_page - 1) // per_page

    # Get current page books
    cursor.execute("SELECT * FROM books LIMIT %s OFFSET %s", (per_page, offset))
    books = cursor.fetchall()
    cursor.close()

    return render_template('admin_view.html', books=books, page=page, total_pages=total_pages)
# Student dashboard
@app.route('/student')
def student_dashboard():
    if 'email' not in session or session.get('role') != 'student':
        return redirect(url_for('login_page'))

    search = request.args.get('search', '')
    cursor = db.cursor()
    if search:
        query = "SELECT * FROM books WHERE title LIKE %s OR author LIKE %s"
        cursor.execute(query, ("%{}%".format(search), "%{}%".format(search)))

    else:
        cursor.execute("SELECT * FROM books")
    books = cursor.fetchall()
    cursor.close()
    return render_template('student_view.html', books=books, search=search)

# Borrow book
@app.route('/borrow/<int:book_id>', methods=['POST'])
def borrow_book(book_id):
    if 'email' not in session or session.get('role') != 'student':
        return redirect(url_for('login_page'))

    student_email = session['email']
    cursor = db.cursor()

    # Check if the student already borrowed 2 books
    cursor.execute("SELECT COUNT(*) AS count FROM borrowed_books WHERE student_email = %s", (student_email,))
    count = cursor.fetchone()['count']
    
    if count >= 2:
        flash('You can only borrow up to 2 books at a time.')
        return redirect(url_for('student_dashboard'))

    # Check if book is already borrowed
    cursor.execute("SELECT status FROM books WHERE id = %s", (book_id,))
    book = cursor.fetchone()
    if book and book['status'] == 'borrowed':
        flash('Book is already borrowed.')
        return redirect(url_for('student_dashboard'))

    # Mark book as borrowed
    cursor.execute("UPDATE books SET status = 'borrowed' WHERE id = %s", (book_id,))
    
    # Insert into borrowed_books table
    cursor.execute("INSERT INTO borrowed_books (student_email, book_id) VALUES (%s, %s)", (student_email, book_id))
    
    db.commit()
    cursor.close()
    flash('Book borrowed successfully!')
    return redirect(url_for('student_dashboard'))


# to check the borrowed book of student
@app.route('/my-borrowed-books')
def my_borrowed_books():
    if 'email' not in session or session.get('role') != 'student':
        return redirect(url_for('login_page'))

    student_email = session['email']
    cursor = db.cursor()
    query = """
        SELECT books.id, books.title, books.author, borrowed_books.borrow_date
        FROM borrowed_books
        JOIN books ON borrowed_books.book_id = books.id
        WHERE borrowed_books.student_email = %s
    """
    cursor.execute(query, (student_email,))
    borrowed = cursor.fetchall()
    cursor.close()

    return render_template('my_borrowed_books.html', books=borrowed)


# Show borrowed books for admin 
@app.route('/borrowed-records')
def view_borrowed_records():
    if 'email' not in session or session.get('role') != 'admin':
        return redirect(url_for('login_page'))

    cursor = db.cursor()
    query = """
        SELECT users.name, users.email, books.title, books.author, borrowed_books.borrow_date
        FROM borrowed_books
        JOIN users ON borrowed_books.student_email = users.email
        JOIN books ON borrowed_books.book_id = books.id
    """
    cursor.execute(query)
    records = cursor.fetchall()
    cursor.close()

    return render_template('borrowed_records.html', records=records)

# Return book
@app.route('/return/<int:book_id>', methods=['POST'])
def return_book(book_id):
    if 'email' not in session or session.get('role') != 'student':
        return redirect(url_for('login_page'))

    student_email = session['email']
    cursor = db.cursor()

    # 1. Get borrow date before deleting
    cursor.execute("""
        SELECT borrow_date FROM borrowed_books 
        WHERE student_email = %s AND book_id = %s
    """, (student_email, book_id))
    borrow_record = cursor.fetchone()

    if borrow_record:
        borrow_date = borrow_record['borrow_date']

        # 2. Save to borrow_history
        cursor.execute("""
            INSERT INTO borrow_history (student_email, book_id, borrow_date, return_date)
            VALUES (%s, %s, %s, NOW())
        """, (student_email, book_id, borrow_date))

        # 3. Delete from borrowed_books
        cursor.execute("DELETE FROM borrowed_books WHERE student_email = %s AND book_id = %s", (student_email, book_id))

        # 4. Mark book as available
        cursor.execute("UPDATE books SET status = 'available' WHERE id = %s", (book_id,))

        db.commit()
        flash('Book returned and recorded in history.')
    else:
        flash('No borrow record found.')

    cursor.close()
    return redirect(url_for('my_borrowed_books'))

# borrow-history
@app.route('/borrow-history')
def borrow_history():
    if 'email' not in session or session.get('role') != 'student':
        return redirect(url_for('login_page'))

    student_email = session['email']
    cursor = db.cursor()
    query = """
        SELECT books.id AS book_id, books.title, borrow_history.student_email,
               borrow_history.borrow_date, borrow_history.return_date
        FROM borrow_history
        JOIN books ON borrow_history.book_id = books.id
        WHERE borrow_history.student_email = %s
        ORDER BY borrow_history.return_date DESC
    """
    cursor.execute(query, (student_email,))
    records = cursor.fetchall()
    cursor.close()

    return render_template('borrow_history.html', records=records)


# Logout
@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully!')
    return redirect(url_for('login_page'))


# Register Page (GET)
@app.route('/register', methods=['GET'])
def show_register_form():
    return render_template('register.html')


# Register Form Handler (POST)
@app.route('/register', methods=['POST'])
def register_user():
    name = request.form['name']
    email = request.form['email']
    password = request.form['password']
    age = request.form.get('age', None)
    role = request.form['role']

    # Check if email already exists
    cursor = db.cursor()
    cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
    existing_user = cursor.fetchone()

    if existing_user:
        flash("Email already registered. Please login.")
        return redirect(url_for('login_page'))

    # Hash password   
    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    # Insert into database
    insert_query = "INSERT INTO users (name, email, password, role) VALUES (%s, %s, %s, %s)"
    cursor.execute(insert_query, (name, email, hashed_password, role))
    db.commit()
    cursor.close()

    flash('Registration successful! You can now log in.')
    return redirect(url_for('login_page'))





#GET the all books
@app.route('/books', methods=['GET'])
def get_books():
    cursor = db.cursor()  # dictionary=True returns column names
    cursor.execute("SELECT * FROM books")
    books = cursor.fetchall()
    cursor.close()
    return jsonify(books)


# Add a new book (POST)
@app.route('/books', methods=['POST'])
@cross_origin(supports_credentials=True)
def add_book():
    #print("Current session:", dict(session))  # print session keys and values
    # print("Request cookies:", request.cookies)  # print cookies sent by client
    if 'role' not in session or session['role'] != 'admin':
        return jsonify({'error': 'Unauthorized'}), 403
    data = request.get_json()  # Get data sent by frontend or Postman
    title = data.get('title')
    author = data.get('author')
    status = data.get('status')

    if not title or not author or not status:
        return jsonify({'error': 'Missing title, author or status'}), 400

    cursor = db.cursor()
    cursor.execute("INSERT INTO books (title, author, status) VALUES (%s, %s, %s)", (title, author, status))
    db.commit()
    cursor.close()

    return jsonify ({'message': 'Book added successfully!'}), 201

# Create Update books (PUT)
@app.route('/books/<int:book_id>', methods=['PUT'])
@cross_origin(supports_credentials=True)
def update_book(book_id):
    data = request.json
    title = data['title']
    author = data['author']
    status = data['status']
    cursor = db.cursor()
    cursor.execute("UPDATE books SET title=%s, author=%s, status=%s WHERE id=%s", (title, author, status, book_id))
    db.commit()
    cursor.close()

    return jsonify({'message' : 'Book updated Successfully! '})


# Delete  the book (DELETE)
@app.route('/books/<int:book_id>', methods=['DELETE'])
def delete_book(book_id):
    cursor = db.cursor()
    cursor.execute("DELETE FROM books WHERE id=%s", (book_id,))
    db.commit()
    cursor.close()

    return jsonify({'message': 'Book deleted successfully'})


# Show returned book history for admin
@app.route('/returned-records')
def returned_records():
    if 'email' not in session or session.get('role') != 'admin':
        return redirect(url_for('login_page'))

    cursor = db.cursor()
    
    query = """
    SELECT bh.id, b.title, bh.student_email, bh.borrow_date, bh.return_date
    FROM borrow_history bh
    JOIN books b ON bh.book_id = b.id
    WHERE bh.return_date IS NOT NULL
    """
    cursor.execute(query)
    returned_books = cursor.fetchall()
    cursor.close()

    return render_template("returned_records.html", returned_books=returned_books)

"""   No need after add the section 
    books = []
    for row in rows:
        books.append({
            'id': row[0],
            'title': row[1],
            'author': row[2],
            'status': row[3],
        })
    return jsonify(books)
"""

if __name__ == '__main__':
    app.run(debug=True)

