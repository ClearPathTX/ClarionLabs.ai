"""
Top common passwords list for validation.

Based on NIST SP 800-63B recommendation to check against commonly-used
and compromised passwords. This is a lightweight in-memory check against
the most prevalent weak passwords.
"""

COMMON_PASSWORDS: frozenset[str] = frozenset({
    # Top 100 most common passwords (various breach compilations)
    "123456", "password", "12345678", "qwerty", "123456789",
    "12345", "1234", "111111", "1234567", "dragon",
    "123123", "baseball", "abc123", "football", "monkey",
    "letmein", "shadow", "master", "666666", "qwertyuiop",
    "123321", "mustang", "1234567890", "michael", "654321",
    "superman", "1qaz2wsx", "7777777", "121212", "000000",
    "qazwsx", "123qwe", "killer", "trustno1", "jordan",
    "jennifer", "zxcvbnm", "asdfgh", "hunter", "buster",
    "soccer", "harley", "batman", "andrew", "tigger",
    "sunshine", "iloveyou", "2000", "charlie", "robert",
    "thomas", "hockey", "ranger", "daniel", "starwars",
    "klaster", "112233", "george", "computer", "michelle",
    "jessica", "pepper", "1111", "zxcvbn", "555555",
    "11111111", "131313", "freedom", "777777", "pass",
    "maggie", "159753", "aaaaaa", "ginger", "princess",
    "joshua", "cheese", "amanda", "summer", "love",
    "ashley", "nicole", "chelsea", "biteme", "matthew",
    "access", "yankees", "987654321", "dallas", "austin",
    "thunder", "taylor", "matrix", "mobilemail", "mom",
    "monitor", "monitoring", "montana", "moon", "moscow",
    # Common patterns
    "password1", "password12", "password123", "password1234",
    "qwerty123", "qwerty1", "qwerty12",
    "abc1234", "abc12345", "abcd1234", "abcdef",
    "admin", "admin123", "administrator", "root", "toor",
    "login", "welcome", "welcome1", "welcome123",
    "changeme", "changeme1", "letmein1",
    "passw0rd", "p@ssword", "p@ssw0rd", "pa$$word",
    "test", "test123", "test1234", "testing", "testing123",
    "guest", "guest123", "default", "default1",
    "master123", "master1", "qwer1234", "1q2w3e4r",
    "1q2w3e", "1q2w3e4r5t", "zaq12wsx", "!qaz2wsx",
    # Keyboard walks
    "asdfghjkl", "qwertyui", "zxcvbnm1", "asdf1234",
    "1234qwer", "qweasdzxc", "1qazxsw2",
    # Simple sequences
    "abcdefgh", "87654321", "0987654321", "11111", "99999999",
    "88888888", "00000000", "12341234", "11112222",
    # Healthcare/industry common
    "medical", "patient", "health", "doctor", "hospital",
    "nursing", "pharma",
})
