from fastapi import FastAPI, Depends, HTTPException, status, Query
from pydantic import BaseModel
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from passlib.context import CryptContext
from jose import JWTError, jwt
from datetime import date, datetime, timedelta
from typing import List, Optional

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


DB_CONFIG = {
    "dbname": "budget_tracker",
    "user": "postgres",
    "password": "something123",
    "host": "localhost",
    "port": "5432",
}
# DB_CONFIG = {
#     "dbname": "defaultdb",
#     "user": "avnadmin",
#     "password": "AVNS_Vo_8Jwm8PC1haf0MsJI",  # Replace with your password
#     "host": "amrtzexpense-postgres-amrtzexpensetracker.h.aivencloud.com",
#     "port": "28106",
# }

SECRET_KEY = "your-secret-key"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


def get_db():
    connection = None
    cursor = None
    try:
        connection = psycopg2.connect(**DB_CONFIG)
        cursor = connection.cursor(cursor_factory=RealDictCursor)
        yield cursor
    except psycopg2.OperationalError as e:
        raise HTTPException(status_code=500, detail="Database connection error")
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()


# Authentication utility functions
def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against a hashed password."""
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(data: dict) -> str:
    """Create a JWT access token with an expiration time."""
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def get_current_user(
    token: str = Depends(oauth2_scheme), cursor=Depends(get_db)
) -> dict:
    """Retrieve the current authenticated user from the JWT token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
    user = cursor.fetchone()
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user


# Pydantic Models for Request and Response Validation
## User Models
class UserBase(BaseModel):
    username: str


class UserCreate(UserBase):
    password: str


class User(UserBase):
    id: int


## Expense Category Models
class Category(BaseModel):
    id: int
    name: str


class CategoryCreate(BaseModel):
    name: str


## Expense Models
class Expense(BaseModel):
    id: int
    amount: float
    description: str
    date: date
    categoryId: int


class ExpenseCreate(BaseModel):
    amount: float
    description: str
    date: date
    categoryId: int


## Income Category Models
class IncomeCategory(BaseModel):
    id: int
    name: str


class IncomeCategoryCreate(BaseModel):
    name: str


## Income Models
class Income(BaseModel):
    id: int
    amount: float
    description: str
    date: date
    categoryId: int


class IncomeCreate(BaseModel):
    amount: float
    description: str
    date: date
    categoryId: int


## Summary Models for Visualizations
class IncomeExpenseSummary(BaseModel):
    date: str  # Format: "YYYY-MM"
    total_income: float
    total_expenses: float


class ExpenseByCategory(BaseModel):
    category_name: str
    total_amount: float


# RESTful API Endpoints


## User Endpoints
@app.post("/users", response_model=User, status_code=201)
def create_user(user: UserCreate, cursor=Depends(get_db)):
    """Register a new user."""
    cursor.execute("SELECT id FROM users WHERE username = %s", (user.username,))
    if cursor.fetchone():
        raise HTTPException(status_code=400, detail="Username already exists")
    hashed_password = hash_password(user.password)
    sql = "INSERT INTO users (username, hashed_password) VALUES (%s, %s) RETURNING id"
    cursor.execute(sql, (user.username, hashed_password))
    user_id = cursor.fetchone()["id"]
    cursor.connection.commit()
    return {"id": user_id, "username": user.username}


@app.post("/token")
def login(form_data: OAuth2PasswordRequestForm = Depends(), cursor=Depends(get_db)):
    """Authenticate a user and return a JWT token."""
    cursor.execute("SELECT * FROM users WHERE username = %s", (form_data.username,))
    user = cursor.fetchone()
    if not user or not verify_password(form_data.password, user["hashed_password"]):
        raise HTTPException(status_code=400, detail="Incorrect username or password")
    access_token = create_access_token(data={"sub": user["username"]})
    return {"access_token": access_token, "token_type": "bearer"}


## Expense Category Endpoints
@app.get("/categories", response_model=List[Category])
def get_categories(
    current_user: dict = Depends(get_current_user), cursor=Depends(get_db)
):
    """Get all expense categories for the authenticated user."""
    user_id = current_user["id"]
    cursor.execute("SELECT id, name FROM categories WHERE user_id = %s", (user_id,))
    categories = cursor.fetchall()
    return categories


@app.post("/categories", response_model=Category, status_code=201)
def create_category(
    category: CategoryCreate,
    current_user: dict = Depends(get_current_user),
    cursor=Depends(get_db),
):
    """Create a new expense category for the authenticated user."""
    user_id = current_user["id"]
    sql = "INSERT INTO categories (name, user_id) VALUES (%s, %s) RETURNING id"
    cursor.execute(sql, (category.name, user_id))
    category_id = cursor.fetchone()["id"]
    cursor.connection.commit()
    return {"id": category_id, "name": category.name}


## Expense Endpoints
@app.get("/expenses", response_model=List[Expense])
def get_expenses(
    current_user: dict = Depends(get_current_user), cursor=Depends(get_db)
):
    """Get all expenses for the authenticated user."""
    user_id = current_user["id"]
    cursor.execute(
        'SELECT id, amount, description, date, category_id AS "categoryId" FROM expenses WHERE user_id = %s',
        (user_id,),
    )
    expenses = cursor.fetchall()
    return expenses


@app.post("/expenses", response_model=Expense, status_code=201)
def create_expense(
    expense: ExpenseCreate,
    current_user: dict = Depends(get_current_user),
    cursor=Depends(get_db),
):
    """Create a new expense for the authenticated user."""
    user_id = current_user["id"]
    # Validate category belongs to the user
    cursor.execute(
        "SELECT id FROM categories WHERE id = %s AND user_id = %s",
        (expense.categoryId, user_id),
    )
    if cursor.fetchone() is None:
        raise HTTPException(
            status_code=400, detail="Category does not exist or does not belong to user"
        )
    sql = "INSERT INTO expenses (amount, description, date, category_id, user_id) VALUES (%s, %s, %s, %s, %s) RETURNING id"
    cursor.execute(
        sql,
        (
            expense.amount,
            expense.description,
            expense.date,
            expense.categoryId,
            user_id,
        ),
    )
    expense_id = cursor.fetchone()["id"]
    cursor.connection.commit()
    return {**expense.dict(), "id": expense_id}


@app.delete("/expenses/{id}", status_code=204)
def delete_expense(
    id: int, current_user: dict = Depends(get_current_user), cursor=Depends(get_db)
):
    """Delete an expense if it belongs to the authenticated user."""
    user_id = current_user["id"]
    cursor.execute("DELETE FROM expenses WHERE id = %s AND user_id = %s", (id, user_id))
    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=404, detail="Expense not found or does not belong to user"
        )
    cursor.connection.commit()
    return None


## Income Category Endpoints
@app.get("/income-categories", response_model=List[IncomeCategory])
def get_income_categories(
    current_user: dict = Depends(get_current_user), cursor=Depends(get_db)
):
    """Get all income categories for the authenticated user."""
    user_id = current_user["id"]
    cursor.execute(
        "SELECT id, name FROM income_categories WHERE user_id = %s", (user_id,)
    )
    categories = cursor.fetchall()
    return categories


@app.post("/income-categories", response_model=IncomeCategory, status_code=201)
def create_income_category(
    category: IncomeCategoryCreate,
    current_user: dict = Depends(get_current_user),
    cursor=Depends(get_db),
):
    """Create a new income category for the authenticated user."""
    user_id = current_user["id"]
    sql = "INSERT INTO income_categories (name, user_id) VALUES (%s, %s) RETURNING id"
    cursor.execute(sql, (category.name, user_id))
    category_id = cursor.fetchone()["id"]
    cursor.connection.commit()
    return {"id": category_id, "name": category.name}


## Income Endpoints
@app.get("/income", response_model=List[Income])
def get_income(current_user: dict = Depends(get_current_user), cursor=Depends(get_db)):
    """Get all income entries for the authenticated user."""
    user_id = current_user["id"]
    cursor.execute(
        'SELECT id, amount, description, date, category_id AS "categoryId" FROM income WHERE user_id = %s',
        (user_id,),
    )
    income = cursor.fetchall()
    return income


@app.post("/income", response_model=Income, status_code=201)
def create_income(
    income: IncomeCreate,
    current_user: dict = Depends(get_current_user),
    cursor=Depends(get_db),
):
    """Create a new income entry for the authenticated user."""
    user_id = current_user["id"]
    # Validate income category belongs to the user
    cursor.execute(
        "SELECT id FROM income_categories WHERE id = %s AND user_id = %s",
        (income.categoryId, user_id),
    )
    if cursor.fetchone() is None:
        raise HTTPException(
            status_code=400,
            detail="Income category does not exist or does not belong to user",
        )
    sql = "INSERT INTO income (amount, description, date, category_id, user_id) VALUES (%s, %s, %s, %s, %s) RETURNING id"
    cursor.execute(
        sql,
        (income.amount, income.description, income.date, income.categoryId, user_id),
    )
    income_id = cursor.fetchone()["id"]
    cursor.connection.commit()
    return {**income.dict(), "id": income_id}


@app.delete("/income/{id}", status_code=204)
def delete_income(
    id: int, current_user: dict = Depends(get_current_user), cursor=Depends(get_db)
):
    """Delete an income entry if it belongs to the authenticated user."""
    user_id = current_user["id"]
    cursor.execute("DELETE FROM income WHERE id = %s AND user_id = %s", (id, user_id))
    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=404, detail="Income not found or does not belong to user"
        )
    cursor.connection.commit()
    return None


## Summary Endpoints for Visualizations
@app.get("/summary/income-expenses", response_model=List[IncomeExpenseSummary])
def get_income_expenses_summary(
    start_date: Optional[date] = Query(
        None, description="Start date (e.g., 2023-01-01)"
    ),
    end_date: Optional[date] = Query(None, description="End date (e.g., 2023-12-31)"),
    current_user: dict = Depends(get_current_user),
    cursor=Depends(get_db),
):
    """Get monthly income and expense totals for bar/line graphs."""
    user_id = current_user["id"]
    date_filter = ""
    params = [user_id]
    if start_date:
        date_filter += " AND date >= %s"
        params.append(start_date)
    if end_date:
        date_filter += " AND date <= %s"
        params.append(end_date)

    # Query income by month
    income_query = f"""
        SELECT TO_CHAR(DATE_TRUNC('month', date), 'YYYY-MM') AS month, SUM(amount) AS total_income
        FROM income
        WHERE user_id = %s {date_filter}
        GROUP BY month
        ORDER BY month
    """
    cursor.execute(income_query, params)
    income_data = cursor.fetchall()

    # Query expenses by month
    expenses_query = f"""
        SELECT TO_CHAR(DATE_TRUNC('month', date), 'YYYY-MM') AS month, SUM(amount) AS total_expenses
        FROM expenses
        WHERE user_id = %s {date_filter}
        GROUP BY month
        ORDER BY month
    """
    cursor.execute(expenses_query, params)
    expenses_data = cursor.fetchall()

    # Merge income and expenses into a summary
    summary_dict = {}
    for row in income_data:
        month = row["month"]
        summary_dict[month] = {
            "date": month,
            "total_income": float(row["total_income"]),
            "total_expenses": 0.0,
        }
    for row in expenses_data:
        month = row["month"]
        if month not in summary_dict:
            summary_dict[month] = {
                "date": month,
                "total_income": 0.0,
                "total_expenses": 0.0,
            }
        summary_dict[month]["total_expenses"] = float(row["total_expenses"])

    summary_list = list(summary_dict.values())
    summary_list.sort(key=lambda x: x["date"])
    return summary_list


@app.get("/summary/expenses-by-category", response_model=List[ExpenseByCategory])
def get_expenses_by_category(
    start_date: Optional[date] = Query(
        None, description="Start date (e.g., 2023-01-01)"
    ),
    end_date: Optional[date] = Query(None, description="End date (e.g., 2023-12-31)"),
    current_user: dict = Depends(get_current_user),
    cursor=Depends(get_db),
):
    """Get total expenses per category for pie chart."""
    user_id = current_user["id"]
    date_filter = ""
    params = [user_id]
    if start_date:
        date_filter += " AND e.date >= %s"
        params.append(start_date)
    if end_date:
        date_filter += " AND e.date <= %s"
        params.append(end_date)

    query = f"""
        SELECT c.name AS category_name, SUM(e.amount) AS total_amount
        FROM expenses e
        JOIN categories c ON e.category_id = c.id
        WHERE e.user_id = %s {date_filter}
        GROUP BY c.name
    """
    cursor.execute(query, params)
    result = cursor.fetchall()
    return [
        {
            "category_name": row["category_name"],
            "total_amount": float(row["total_amount"]),
        }
        for row in result
    ]


# Run the app with: uvicorn main:app --reload
