-- SQL Script to create databases for Laser Marking System
-- Run this script in SQL Server Management Studio as a user with CREATE DATABASE permissions

-- Create LaserMarkingDB if it doesn't exist
IF NOT EXISTS (SELECT name FROM sys.databases WHERE name = 'LaserMarkingDB')
BEGIN
    CREATE DATABASE LaserMarkingDB;
    PRINT 'LaserMarkingDB created successfully';
END
ELSE
BEGIN
    PRINT 'LaserMarkingDB already exists';
END

-- Create MESDB3 if it doesn't exist
IF NOT EXISTS (SELECT name FROM sys.databases WHERE name = 'MESDB3')
BEGIN
    CREATE DATABASE MESDB3;
    PRINT 'MESDB3 created successfully';
END
ELSE
BEGIN
    PRINT 'MESDB3 already exists';
END

-- Grant permissions to sa2 user (if it exists)
IF EXISTS (SELECT name FROM sys.server_principals WHERE name = 'sa2')
BEGIN
    -- Grant permissions on LaserMarkingDB
    USE LaserMarkingDB;
    IF NOT EXISTS (SELECT name FROM sys.database_principals WHERE name = 'sa2')
    BEGIN
        CREATE USER [sa2] FOR LOGIN [sa2];
    END
    ALTER ROLE db_owner ADD MEMBER [sa2];
    PRINT 'Granted permissions to sa2 on LaserMarkingDB';
    
    -- Grant permissions on MESDB3
    USE MESDB3;
    IF NOT EXISTS (SELECT name FROM sys.database_principals WHERE name = 'sa2')
    BEGIN
        CREATE USER [sa2] FOR LOGIN [sa2];
    END
    ALTER ROLE db_owner ADD MEMBER [sa2];
    PRINT 'Granted permissions to sa2 on MESDB3';
END
ELSE
BEGIN
    PRINT 'Warning: sa2 login does not exist. Please create it or use a different user.';
END

PRINT 'Database creation script completed.';
PRINT 'You can now run the Laser Marking System application.'; 