"""Reference lists for the synthetic population. ALL DATA GENERATED FROM THESE IS SYNTHETIC."""
from __future__ import annotations

# Region weights: Karnataka-heavy
REGIONS = {"kannada": 0.45, "telugu": 0.14, "tamil": 0.12, "hindi": 0.12, "urdu": 0.11, "malayalam": 0.06}

MALE_GIVEN = {
    "kannada": [
        "Ravi", "Manjunath", "Suresh", "Ramesh", "Prakash", "Mahesh", "Naveen", "Kiran", "Santosh", "Shivakumar",
        "Basavaraj", "Mallikarjun", "Raghavendra", "Chetan", "Darshan", "Girish", "Harish", "Lokesh", "Madhu",
        "Nagaraj", "Pavan", "Puneeth", "Sachin", "Shashank", "Sudeep", "Tejas", "Umesh", "Vinay", "Yogesh",
        "Anand", "Bharath", "Deepak", "Gowtham", "Hemanth", "Jagadish", "Karthik", "Mohan", "Nandish", "Praveen",
    ],
    "telugu": [
        "Venkatesh", "Srinivas", "Ravi Teja", "Naresh", "Sai Kumar", "Chaitanya", "Prasad", "Rambabu", "Sridhar",
        "Venkata Ramana", "Anil", "Bhaskar", "Gopi", "Krishna", "Mahendra", "Nagendra", "Pradeep", "Satish",
    ],
    "tamil": [
        "Karthikeyan", "Senthil", "Murugan", "Saravanan", "Arun", "Balaji", "Dinesh", "Ganesh", "Ilango", "Kumaran",
        "Manikandan", "Prabhu", "Rajesh", "Selvam", "Tamilselvan", "Vignesh", "Vijay", "Ashok",
    ],
    "hindi": [
        "Rahul", "Amit", "Rohit", "Sanjay", "Vikas", "Ajay", "Deepak", "Manoj", "Pankaj", "Rakesh", "Sunil",
        "Vivek", "Ankit", "Gaurav", "Nitin", "Sandeep", "Abhishek", "Ravi Kumar",
    ],
    "urdu": [
        "Mohammed Imran", "Mohammed Irfan", "Syed Ali", "Abdul Rahman", "Mohammed Asif", "Imran", "Irfan", "Salman",
        "Faizan", "Arshad", "Javed", "Mujeeb", "Nawaz", "Rizwan", "Sameer", "Shahid", "Tabrez", "Zubair",
    ],
    "malayalam": [
        "Anil", "Biju", "Jijo", "Jithin", "Manu", "Nithin", "Rijo", "Sajan", "Shibu", "Sreejith", "Vipin", "Akhil",
    ],
}

FEMALE_GIVEN = {
    "kannada": [
        "Lakshmi", "Kavya", "Divya", "Sowmya", "Pooja", "Rekha", "Shilpa", "Suma", "Bhavya", "Chaitra", "Deepa",
        "Geetha", "Harini", "Jyothi", "Kavitha", "Manjula", "Nandini", "Pallavi", "Ramya", "Sahana", "Shwetha",
        "Sindhu", "Spoorthi", "Tejaswini", "Usha", "Vani", "Yashoda", "Anitha", "Asha", "Bhagya", "Hema",
        "Meghana", "Nayana", "Roopa", "Savitha", "Shruthi", "Sneha", "Vidya",
    ],
    "telugu": [
        "Lakshmi Devi", "Padma", "Sravani", "Swathi", "Anusha", "Bhavani", "Durga", "Haritha", "Lavanya", "Madhavi",
        "Prasanna", "Ramya Sri", "Sirisha", "Sujatha", "Vijaya Lakshmi",
    ],
    "tamil": [
        "Priya", "Kalaiselvi", "Meena", "Revathi", "Saranya", "Selvi", "Tamilarasi", "Vasuki", "Abirami", "Dhanalakshmi",
        "Gayathri", "Janani", "Kowsalya", "Malathi", "Nithya", "Sangeetha",
    ],
    "hindi": [
        "Pooja Kumari", "Priyanka", "Neha", "Anjali", "Kiran", "Sunita", "Rani", "Sapna", "Komal", "Nisha",
        "Preeti", "Rinki", "Shalini", "Sonam", "Mamta", "Lakshmi Devi",
    ],
    "urdu": [
        "Ayesha", "Fathima", "Nazia", "Shabana", "Asma", "Farheen", "Heena", "Mehrunnisa", "Nasreen", "Reshma",
        "Rukhsar", "Sana", "Shaheen", "Tabassum", "Zainab", "Ayesha Banu",
    ],
    "malayalam": ["Anju", "Aswathy", "Divya Mol", "Jincy", "Neethu", "Remya", "Sreelakshmi", "Soumya", "Teena", "Lini"],
}

# Father / guardian given names (adult men)
GUARDIAN_GIVEN = {
    "kannada": [
        "Krishnappa", "Ramappa", "Siddappa", "Hanumanthappa", "Muniyappa", "Basavaraju", "Chikkanna", "Doddanna",
        "Gangadhar", "Honnappa", "Kempegowda", "Lingaraju", "Mallesh", "Nanjundappa", "Puttaswamy", "Rangaswamy",
        "Shivanna", "Thimmappa", "Venkatappa", "Yellappa", "Nagaraju", "Manjunatha", "Ramesh", "Suresh", "Kumar",
        "Shankar", "Raju", "Narayana", "Govindaraju", "Mariyappa", "Boregowda", "Channabasappa", "Devaraju",
        "Eshwarappa", "Gurusiddappa", "Halappa", "Jayaramu", "Kalappa", "Lakshmanappa", "Mahadevappa", "Nagappa",
        "Onkarappa", "Parameshwarappa", "Revanna", "Sannaiah", "Thippeswamy", "Umapathi", "Veerabhadrappa",
        "Annaiah", "Byrappa", "Chandrappa", "Dyavappa", "Giriyappa", "Hombalaiah", "Javaregowda", "Kariyappa",
        "Madaiah", "Ningappa", "Papanna", "Rajanna", "Somashekar", "Shivalingaiah", "Thammaiah", "Vishwanath",
    ],
    "telugu": [
        "Venkata Rao", "Subba Rao", "Ramaiah", "Narasimhulu", "Chinnaiah", "Pullaiah", "Srinivasulu", "Yadagiri",
        "Anjaneyulu", "Bhaskar Rao", "Chandraiah", "Dasaratha", "Gangadhar Rao", "Hanumaiah", "Jagannadham",
        "Kotaiah", "Lingaiah", "Malakondaiah", "Nageswara Rao", "Obulesu", "Pedda Reddy", "Raghavaiah", "Sambaiah",
        "Tirupataiah", "Veeraiah", "Yellaiah", "Satyanarayana", "Koteswara Rao",
    ],
    "tamil": [
        "Murugesan", "Palanisamy", "Rajendran", "Subramani", "Krishnan", "Arumugam", "Periyasamy", "Ramasamy",
        "Annamalai", "Chinnasamy", "Duraisamy", "Ganesan", "Kandasamy", "Karuppusamy", "Mariappan", "Muthusamy",
        "Natarajan", "Paramasivam", "Ponnusamy", "Rajagopal", "Sekar", "Shanmugam", "Thangaraj", "Velusamy",
        "Venkatesan", "Elumalai", "Sivakumar", "Kaliappan",
    ],
    "hindi": [
        "Ram Prasad", "Shyam Lal", "Mohan Lal", "Rajendra Prasad", "Suresh Chand", "Om Prakash", "Ramesh Kumar",
        "Bhagwan Das", "Dinesh Chandra", "Gopal Krishna", "Hari Narayan", "Jagdish Prasad", "Kailash Chand",
        "Lakhan Singh", "Mahesh Chand", "Naresh Kumar", "Prem Shankar", "Radhe Shyam", "Satish Chandra",
        "Uday Bhan", "Vinod Kumar", "Brij Mohan", "Chhote Lal", "Devendra Singh", "Girdhari Lal", "Jai Prakash",
    ],
    "urdu": [
        "Abdul Khader", "Mohammed Hussain", "Syed Ahmed", "Abdul Gafoor", "Mohammed Yusuf", "Khaja Mohiuddin",
        "Abdul Rasheed", "Abdul Sattar", "Ameer Jan", "Fakruddin", "Ghouse Pasha", "Hafeez Khan", "Ibrahim Sab",
        "Jaffer Sadiq", "Kareem Sab", "Liyakath Ali", "Mehaboob Basha", "Nazeer Ahmed", "Riyaz Ahmed",
        "Shafi Ulla", "Tajuddin", "Usman Khan", "Wajid Ali", "Zakir Hussain", "Imtiyaz Ahmed", "Moinuddin",
    ],
    "malayalam": [
        "Varghese", "Thomas", "Joseph", "Kuttan", "Gopalan", "Raghavan", "Abraham", "Balakrishnan", "Chacko",
        "Devassy", "Govindan", "Kunjumon", "Mathew", "Narayanan", "Ouseph", "Pappachan", "Sasidharan", "Unnikrishnan",
    ],
}

# Family names / surnames. Kannada/Telugu/Tamil people often use the father's initial instead.
SURNAMES = {
    "kannada": ["Gowda", "Shetty", "Naik", "Patil", "Hegde", "Rao", "Reddy", "Kumar", "Swamy", "Murthy", "Achar", "Poojary"],
    "telugu": ["Reddy", "Naidu", "Rao", "Chowdary", "Varma", "Goud", "Yadav"],
    "tamil": [],  # Tamil names use initials
    "hindi": ["Sharma", "Verma", "Singh", "Yadav", "Gupta", "Prasad", "Kumar", "Mishra", "Paswan"],
    "urdu": ["Khan", "Pasha", "Sheikh", "Baig", "Ahmed", "Hussain", "Shariff"],
    "malayalam": ["Varghese", "Thomas", "Joseph", "Nair", "Menon", "Pillai", "Kurian"],
}

# Husband surnames used for planted married-name changes
MARRIED_SURNAMES = ["Prakash", "Gowda", "Reddy", "Kumar", "Shetty", "Naik", "Rao", "Khan", "Sharma", "Nair", "Murthy"]

# Deliberately common full names, sampled with replacement to create collisions
COMMON_NAMES = {
    "M": ["Ravi Kumar", "Manjunath", "Mohammed Imran", "Naveen Kumar", "Suresh", "Santosh Kumar", "Prakash"],
    "F": ["Lakshmi Devi", "Pooja", "Kavya", "Priya", "Ayesha Banu", "Divya", "Lakshmi"],
}

# district canonical -> (spelling variants, villages)
DISTRICTS = {
    "Bengaluru Urban": (["Bangalore", "Bengaluru", "Bangalore Urban", "Blore"], [
        "Hosakote", "Anekal", "Yelahanka", "Hebbagodi", "Sarjapura", "Jigani", "Attibele", "Kengeri"]),
    "Mysuru": (["Mysore", "Mysuru", "Mysore Dist"], [
        "Nanjangud", "Hunsur", "T Narasipura", "Bannur", "Hampapura", "Bilikere", "Jayapura", "Varuna"]),
    "Tumakuru": (["Tumkur", "Tumakuru", "Tumkuru"], [
        "Gubbi", "Kunigal", "Tiptur", "Sira", "Koratagere", "Hebbur", "Kora", "Nittur"]),
    "Mandya": (["Mandya", "Mandya Dist"], [
        "Maddur", "Malavalli", "Srirangapatna", "Pandavapura", "Keragodu", "Besagarahalli", "Hosaholalu", "Koppa"]),
    "Kolar": (["Kolar", "Kolara"], [
        "Mulbagal", "Bangarapet", "Malur", "Srinivaspur", "Vemagal", "Narasapura", "Kyalanur", "Huthur"]),
    "Chikkaballapura": (["Chikballapur", "Chikkaballapur", "Chikkaballapura"], [
        "Gauribidanur", "Chintamani", "Sidlaghatta", "Bagepalli", "Gudibande", "Nandi", "Mandikal", "Peresandra"]),
    "Belagavi": (["Belgaum", "Belagavi", "Belgavi"], [
        "Gokak", "Athani", "Chikkodi", "Khanapur", "Saundatti", "Raibag", "Kittur", "Hukkeri"]),
}

# Village spelling variants used as noise
VILLAGE_VARIANTS = {
    "Hosakote": ["Hoskote", "Hosakote"], "Sarjapura": ["Sarjapur"], "T Narasipura": ["T.Narsipur", "Tirumakudalu Narasipura"],
    "Bannur": ["Bannuru"], "Kunigal": ["Kunigallu"], "Tiptur": ["Tipturu"], "Srirangapatna": ["Srirangapatnam", "Seringapatam"],
    "Malavalli": ["Malvalli"], "Mulbagal": ["Mulbagilu"], "Bangarapet": ["Bangarpet"], "Srinivaspur": ["Srinivasapura"],
    "Gauribidanur": ["Gowribidanur"], "Sidlaghatta": ["Shidlaghatta"], "Chikkodi": ["Chikodi"], "Saundatti": ["Savadatti"],
    "Gokak": ["Gokaak"], "Nanjangud": ["Nanjanagudu"], "Hunsur": ["Hunasuru"], "Kengeri": ["Kengere"],
}

SCHOOLS = [
    "GHPS {v}", "GHS {v}", "Govt Model Primary School {v}", "Govt Urdu School {v}", "KPS {v}", "Govt High School {v}",
]

COURSES = {
    "Retail": "RET", "IT-ITES": "ITS", "Healthcare Assistant": "HCA", "Electrician": "ELE",
    "Beauty & Wellness": "BNW", "Hospitality": "HOS", "Logistics": "LOG", "Tailoring": "TLR",
}

EMPLOYERS = [
    "Reliance Retail", "Apollo Hospitals", "Teleperformance", "Tata Electronics", "Bosch Ltd", "Shoppers Stop",
    "Big Basket", "Wipro", "Taj Hotels", "Manipal Hospitals", "Flipkart", "Toyota Kirloskar", "Infosys BPM",
    "Lulu Mall", "Decathlon", "Titan Company",
]
DESIGNATIONS = {
    "Retail": ["Sales Associate", "Cashier", "Store Assistant"],
    "IT-ITES": ["Customer Support Executive", "Data Entry Operator", "Process Associate"],
    "Healthcare Assistant": ["General Duty Assistant", "Patient Care Assistant"],
    "Electrician": ["Junior Electrician", "Maintenance Technician"],
    "Beauty & Wellness": ["Beautician", "Spa Assistant"],
    "Hospitality": ["Steward", "Front Office Associate", "Housekeeping Associate"],
    "Logistics": ["Warehouse Associate", "Delivery Executive", "Picker Packer"],
    "Tailoring": ["Sewing Machine Operator", "Quality Checker"],
    None: ["Trainee", "Helper", "Office Assistant", "Sales Associate", "Customer Support Executive"],
}
SALARY_BANDS = ["< 10k", "10k-15k", "15k-20k", "20k-25k", "25k+"]

EMAIL_DOMAINS = ["example.com", "example.in", "mail.example.org"]
